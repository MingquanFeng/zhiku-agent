"""知识采集与导入服务（M-02，PRD 第 5 章）。

任务状态机（PRD 5.5）：
    pending → parsing → cleaning → chunking → completed | partial | failed
单个文件失败不导致整批失败（PRD 5.5）；
重复文件按内容哈希检测并默认跳过（PRD 5.6，MVP 策略）。
"""

import hashlib
import re
import shutil
import urllib.request
from collections.abc import Callable
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.knowledge.chunking import DEFAULT_CHUNKER
from backend.knowledge.models import (
    Chunk,
    Document,
    DocumentSource,
    DocumentVersion,
    IngestionJob,
    IngestionJobItem,
    KnowledgeBase,
)
from backend.knowledge.parsers import get_parser

SessionFactory = Callable[[], Session]


def managed_root() -> Path:
    return get_settings().data_dir / "managed"


def create_job(
    db: Session,
    kb_id: int,
    file_items: list[dict],
    text_items: list[dict],
    url_items: list[dict] | None = None,
):
    """创建导入任务及子项。"""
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
    for spec in url_items or []:
        url = spec["url"].strip()
        parsed = urlparse(url)
        host = parsed.netloc or "web"
        db.add(
            IngestionJobItem(
                job_id=job.id,
                source_type="url",
                source_uri=url,
                file_name=f"{host}.md",
                mode="reference",
                status="pending",
            )
        )
    db.commit()
    db.refresh(job)
    return job


def cancel_job(db: Session, job_id: int) -> IngestionJob | None:
    """取消进行中的导入任务，保留已完成的文档记录（Spec 0018）。"""
    job = db.get(IngestionJob, job_id)
    if job is None:
        return None
    if job.status in {"pending", "parsing"}:
        job.status = "cancelled"
        for item in job.items:
            if item.status == "pending":
                item.status = "skipped"
                item.error = "cancelled by user"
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
            db.refresh(job)
            if job.status == "cancelled":
                if item.status == "pending":
                    item.status = "skipped"
                    item.error = "cancelled by user"
                continue
            _process_item(db, job, item)

        db.refresh(job)
        if job.status == "cancelled":
            db.commit()
            return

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
        item.status = "chunking"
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
            kb.index_status = "stale"
        db.commit()
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        item.status = "failed"
        item.error = str(exc)[:2000]
        db.commit()
    finally:
        _refresh_kb_counts(db, job.knowledge_base_id)


class _HTMLToMarkdownParser(HTMLParser):
    """标准库轻量 HTML 正文提取器，保留标题层级并过滤脚本样式。"""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_title = False
        self.title = ""
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        t = tag.lower()
        if t in {"script", "style", "noscript"}:
            self._skip_depth += 1
        elif t == "title":
            self._in_title = True
        elif self._skip_depth == 0:
            if t in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                self._parts.append(f"\n{'#' * int(t[1])} ")
            elif t in {"p", "div", "section", "article", "li", "br", "tr"}:
                self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "noscript"} and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False
        elif self._skip_depth == 0 and t in {"h1", "h2", "h3", "h4", "h5", "h6", "p"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif self._skip_depth == 0:
            self._parts.append(data)

    def to_markdown(self) -> tuple[str, str]:
        title = re.sub(r"\s+", " ", self.title).strip()
        raw = "".join(self._parts)
        lines = [ln.strip() for ln in raw.splitlines()]
        text = "\n".join(ln for ln in lines if ln)
        return title, text


def _fetch_url_markdown(url: str) -> tuple[bytes, str]:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"unsupported url scheme: {parsed.scheme}")
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "zhiku-agent/0.1 (local-knowledge-importer)"},
    )
    with urllib.request.urlopen(req, timeout=15.0) as resp:
        raw_bytes = resp.read(2 * 1024 * 1024)
    html = raw_bytes.decode("utf-8", errors="replace")
    extractor = _HTMLToMarkdownParser()
    extractor.feed(html)
    title, body = extractor.to_markdown()
    if not body:
        raise ValueError(f"empty web page content: {url}")
    safe_title = re.sub(r'[\\/:*?"<>|]+', "_", title or parsed.netloc or "webpage")[:80]
    md = f"# {title or safe_title}\n\n来源：{url}\n\n{body}\n"
    return md.encode("utf-8"), f"{safe_title}.md"


def _load_source(item: IngestionJobItem) -> tuple[bytes, str]:
    if item.source_type == "paste":
        if item.content is None:
            raise ValueError(f"paste content missing: {item.source_uri}")
        return item.content.encode("utf-8"), item.file_name or "paste.txt"
    if item.source_type == "url":
        return _fetch_url_markdown(item.source_uri)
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
    chunk_items = DEFAULT_CHUNKER.chunk(parsed)
    index_to_model: dict[int, Chunk] = {}
    pending_links: list[tuple[Chunk, int]] = []
    for data in chunk_items:
        is_parent = bool((data.source_offset or {}).get("is_parent"))
        row = Chunk(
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
            parent_chunk_id=None,
            metadata_={"strategy": DEFAULT_CHUNKER.name, "is_parent": is_parent},
        )
        db.add(row)
        index_to_model[data.chunk_index] = row
        if data.parent_chunk_index is not None:
            pending_links.append((row, data.parent_chunk_index))

    if pending_links:
        db.flush()
        for child_row, parent_idx in pending_links:
            parent_row = index_to_model.get(parent_idx)
            if parent_row is not None:
                child_row.parent_chunk_id = parent_row.id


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
