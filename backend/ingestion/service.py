"""知识采集与导入服务（M-02，PRD 第 5 章）。

任务状态机（PRD 5.5）：
    pending → parsing → cleaning → chunking → completed | partial | failed
单个文件失败不导致整批失败（PRD 5.5）；
重复文件按内容哈希检测并默认跳过（PRD 5.6，MVP 策略）。
"""

import hashlib
import os
import shutil
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.chunking import DEFAULT_CHUNKER
from backend.chunking.models import Chunk
from backend.knowledge.models import (
    Document,
    DocumentSource,
    DocumentVersion,
    IngestionJob,
    IngestionJobItem,
    KnowledgeBase,
)
from backend.parsers import get_parser

SessionFactory = Callable[[], Session]

# 托管模式文件根目录，可用环境变量 ZHIKU_DATA_DIR 覆盖（测试隔离用）
def managed_root() -> Path:
    return Path(os.environ.get("ZHIKU_DATA_DIR", "data")) / "managed"


def create_job(db: Session, kb_id: int, file_items: list[dict], text_items: list[dict]):
    """创建导入任务及子项。

    file_items: [{"source_uri", "file_name", "mode"}]
    text_items: [{"title", "content"}]
    """
    job = IngestionJob(knowledge_base_id=kb_id, status="pending")
    db.add(job)
    db.flush()

    for spec in file_items:
        db.add(
            IngestionJobItem(
                job_id=job.id,
                source_type="file",
                source_uri=spec["source_uri"],
                file_name=spec["file_name"],
                mode=spec["mode"],
                status="pending",
            )
        )
    for spec in text_items:
        db.add(
            IngestionJobItem(
                job_id=job.id,
                source_type="paste",
                source_uri=f"paste://{spec['title']}",
                file_name=f"{spec['title']}.txt",
                mode="reference",
                content=spec["content"],
                status="pending",
            )
        )
    db.commit()
    db.refresh(job)
    return job


def process_job(job_id: int, factory: SessionFactory) -> None:
    """后台执行导入任务（同步函数，由 FastAPI 线程池调度）。"""
    with factory() as db:
        job = db.get(IngestionJob, job_id)
        if job is None or job.status != "pending":
            return
        job.status = "parsing"
        db.commit()

        for item in job.items:
            _process_item(db, job, item)

        statuses = {item.status for item in job.items}
        if statuses <= {"failed"}:
            job.status = "failed"
        elif "failed" in statuses:
            job.status = "partial"
        else:
            job.status = "completed"
        db.commit()


def _process_item(db: Session, job: IngestionJob, item: IngestionJobItem) -> None:
    item.status = "parsing"
    db.commit()
    try:
        data, file_name = _load_source(item)
        content_hash = hashlib.sha256(data).hexdigest()

        duplicate = db.scalar(
            select(Document).where(
                Document.knowledge_base_id == job.knowledge_base_id,
                Document.content_hash == content_hash,
            )
        )
        if duplicate is not None:
            # PRD 5.6：重复导入应提示用户选择；MVP 默认跳过并关联已有文档
            item.status = "skipped"
            item.document_id = duplicate.id
            item.error = f"duplicate of document {duplicate.id}"
            db.commit()
            return

        parser = get_parser(file_name)
        parsed = parser.parse(data, file_name)

        if parsed.quality == "failed":
            item.status = "failed"
            item.error = "; ".join(parsed.parse_warnings) or "parse failed"
            db.commit()
            return

        document = Document(
            knowledge_base_id=job.knowledge_base_id,
            title=parsed.title,
            file_name=file_name,
            file_type=parsed.file_type,
            language=parsed.language,
            author=parsed.author,
            content_hash=content_hash,
        )
        db.add(document)
        db.flush()

        version = DocumentVersion(
            document_id=document.id,
            version=1,
            parser_name=parsed.parser_name,
            parser_version=parsed.parser_version,
            parse_status=parsed.quality,
            parse_warnings=parsed.parse_warnings or None,
            parsed_content=parsed.to_dict(),
        )
        db.add(version)
        db.flush()
        document.current_version_id = version.id

        item.status = "cleaning"
        db.commit()

        # 分块（PRD 7：清洗只作用于分块文本，不修改原始文件）
        item.status = "chunking"
        db.commit()
        _create_chunks(db, document, version, parsed.to_dict())

        snapshot_path = None
        if item.mode == "managed" and item.source_type == "file":
            snapshot_path = _copy_managed(
                db, job.knowledge_base_id, item.source_uri.removeprefix("file://")
            )

        db.add(
            DocumentSource(
                document_id=document.id,
                source_type=item.source_type,
                source_uri=item.source_uri,
                mode=item.mode,
                snapshot_path=snapshot_path,
            )
        )
        item.status = "completed"
        item.document_id = document.id
        item.content_hash = content_hash
        kb = db.get(KnowledgeBase, job.knowledge_base_id)
        if kb is not None and kb.index_status == "indexed":
            kb.index_status = "stale"  # 新增片段后标记现有索引过期
        db.commit()
    except Exception as exc:  # noqa: BLE001 单文件失败不影响整批（PRD 5.5）
        db.rollback()
        item.status = "failed"
        item.error = str(exc)[:2000]
        db.commit()
    finally:
        _refresh_kb_counts(db, job.knowledge_base_id)


def _load_source(item: IngestionJobItem) -> tuple[bytes, str]:
    """加载子项原始内容。"""
    if item.source_type == "paste":
        if item.content is None:
            raise ValueError(f"paste content missing: {item.source_uri}")
        return item.content.encode("utf-8"), item.file_name or "paste.txt"
    if item.source_type == "file":
        path = item.source_uri.removeprefix("file://")
        file = Path(path)
        if not file.is_file():
            raise FileNotFoundError(f"source not found: {path}")
        return file.read_bytes(), file.name
    raise ValueError(f"unsupported source type: {item.source_type}")


def _create_chunks(
    db: Session, document: Document, version: DocumentVersion, parsed: dict
) -> None:
    for data in DEFAULT_CHUNKER.chunk(parsed):
        db.add(
            Chunk(
                document_id=document.id,
                document_version_id=version.id,
                knowledge_base_id=document.knowledge_base_id,
                chunk_index=data.chunk_index,
                content=data.content,
                title_path=data.title_path or None,
                page_start=data.page_start,
                page_end=data.page_end,
                source_offset=data.source_offset,
                token_count=data.token_count,
                content_hash=data.content_hash
                or hashlib.sha256(data.content.encode("utf-8")).hexdigest(),
                parent_chunk_id=None,  # 父子分块（PRD 7.6）后续接入
                metadata_={"strategy": DEFAULT_CHUNKER.name},
            )
        )
    db.commit()


def _copy_managed(db: Session, kb_id: int, src: str) -> str:
    kb = db.get(KnowledgeBase, kb_id)
    root = Path(kb.storage_path) if kb and kb.storage_path else managed_root() / f"kb_{kb_id}"
    root.mkdir(parents=True, exist_ok=True)
    dest = root / Path(src).name
    shutil.copy2(src, dest)
    return str(dest)


def _refresh_kb_counts(db: Session, kb_id: int) -> None:
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        return
    kb.document_count = db.scalar(
        select(func.count(Document.id)).where(Document.knowledge_base_id == kb_id)
    )
    kb.chunk_count = db.scalar(
        select(func.count(Chunk.id)).where(Chunk.knowledge_base_id == kb_id)
    )
    db.commit()
