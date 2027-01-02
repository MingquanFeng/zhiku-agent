"""文档导入与查询接口（M-02/M-03，PRD 27.3）。

POST /api/v1/documents/import          导入文档（异步任务）
GET  /api/v1/documents                 文档列表（按知识库过滤）
GET  /api/v1/documents/{id}            文档详情（含解析状态）
GET  /api/v1/documents/{id}/outline    文档目录（标题层级）
GET  /api/v1/ingestion-jobs/{job_id}   导入任务状态
"""

import hashlib
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.db import get_db, get_session_factory
from backend.knowledge import indexing, ingestion, maintenance
from backend.knowledge import models as km
from backend.knowledge import service as kb_service
from backend.knowledge.parsers import SUPPORTED_EXTENSIONS

router = APIRouter(prefix="/api/v1", tags=["documents"])


class FileSource(BaseModel):
    path: str = Field(max_length=2048)
    mode: str = Field(default="reference", pattern="^(reference|managed)$")


class TextSource(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(min_length=1)


class UrlSource(BaseModel):
    url: str = Field(min_length=8, max_length=2048, pattern=r"^https?://.+")


class ImportRequest(BaseModel):
    knowledge_base_id: int
    files: list[FileSource] = Field(default_factory=list)
    texts: list[TextSource] = Field(default_factory=list)
    urls: list[UrlSource] = Field(default_factory=list)

    @model_validator(mode="after")
    def _require_source(self) -> "ImportRequest":
        if not self.files and not self.texts and not self.urls:
            raise ValueError("at least one file, text, or url source is required")
        return self


class ImportAccepted(BaseModel):
    """导入受理结果：任务异步执行，状态经 GET /ingestion-jobs/{job_id} 查询。"""

    job_id: int
    item_count: int


class JobItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_type: str
    source_uri: str
    file_name: str | None
    mode: str
    status: str
    error: str | None
    document_id: int | None


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    status: str
    error: str | None
    created_at: datetime
    updated_at: datetime
    items: list[JobItemOut]


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    title: str
    file_name: str | None
    file_type: str | None
    language: str | None
    author: str | None
    content_hash: str | None
    current_version_id: int | None
    tags: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentOut):
    parse_status: str | None = None
    parse_warnings: list | None = None
    parser_name: str | None = None
    parser_version: str | None = None


class OutlineItem(BaseModel):
    level: int
    text: str
    page: int | None = None


@router.post(
    "/documents/import", response_model=ImportAccepted, status_code=status.HTTP_201_CREATED
)
def import_documents(
    payload: ImportRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    factory=Depends(get_session_factory),
) -> ImportAccepted:
    kb = kb_service.get_kb(db, payload.knowledge_base_id)
    if kb is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")

    file_items: list[dict] = []
    for f in payload.files:
        for path in _expand_path(f.path):
            ext = path.suffix.lower()
            if ext not in SUPPORTED_EXTENSIONS:
                continue  # 文件夹递归时跳过暂不支持的格式
            file_items.append(
                {
                    "source_uri": f"file://{path}",
                    "file_name": path.name,
                    "mode": f.mode,
                }
            )
    if payload.files and not file_items:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "no importable files found (supported: md/txt/pdf/docx/epub/pptx/code)",
        )

    job = ingestion.create_job(
        db,
        payload.knowledge_base_id,
        file_items,
        [t.model_dump() for t in payload.texts],
        [u.model_dump() for u in payload.urls],
    )
    background.add_task(ingestion.process_job, job.id, factory)
    return ImportAccepted(job_id=job.id, item_count=len(job.items))


_IGNORED_DIRS = frozenset(
    {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target", ".next", ".nuxt"}
)


def _expand_path(path_str: str) -> list[Path]:
    """单文件或文件夹递归展开（PRD 5.3 / Spec 0019），自动跳过构建/版本控制噪声目录。"""
    path = Path(path_str).expanduser()
    if path.is_dir():
        results: list[Path] = []
        for p in path.rglob("*"):
            if not p.is_file():
                continue
            if any(part in _IGNORED_DIRS or part.startswith(".") for part in p.relative_to(path).parts[:-1]):
                continue
            if p.name.startswith("."):
                continue
            results.append(p)
        return sorted(results)
    return [path]


SYNC_FOLDERS_KEY = "kb_sync_folders"


class SyncFoldersPayload(BaseModel):
    folders: list[str] = Field(default_factory=list)


class SyncFoldersOut(BaseModel):
    knowledge_base_id: int
    folders: list[str]


class SyncResultOut(BaseModel):
    knowledge_base_id: int
    job_id: int | None
    scanned_files: int
    new_or_changed: int
    skipped_unchanged: int


def _read_all_sync_folders(db: Session) -> dict[str, list[str]]:
    row = db.scalar(select(km.Setting).where(km.Setting.key == SYNC_FOLDERS_KEY))
    if row is None or not isinstance(row.value, dict):
        return {}
    return {str(k): list(v) for k, v in row.value.items() if isinstance(v, list)}


@router.get("/knowledge-bases/{kb_id}/sync-folders", response_model=SyncFoldersOut)
def get_sync_folders(kb_id: int, db: Session = Depends(get_db)) -> SyncFoldersOut:
    if kb_service.get_kb(db, kb_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    mapping = _read_all_sync_folders(db)
    return SyncFoldersOut(knowledge_base_id=kb_id, folders=mapping.get(str(kb_id), []))


@router.put("/knowledge-bases/{kb_id}/sync-folders", response_model=SyncFoldersOut)
def update_sync_folders(
    kb_id: int, payload: SyncFoldersPayload, db: Session = Depends(get_db)
) -> SyncFoldersOut:
    if kb_service.get_kb(db, kb_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    cleaned: list[str] = []
    for raw in payload.folders:
        p_str = raw.strip()
        if not p_str:
            continue
        resolved = Path(p_str).expanduser().resolve()
        if not resolved.is_dir():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"directory not found: {p_str}")
        r_str = str(resolved)
        if r_str not in cleaned:
            cleaned.append(r_str)

    mapping = _read_all_sync_folders(db)
    mapping[str(kb_id)] = cleaned
    row = db.scalar(select(km.Setting).where(km.Setting.key == SYNC_FOLDERS_KEY))
    if row is None:
        db.add(km.Setting(key=SYNC_FOLDERS_KEY, value=mapping))
    else:
        row.value = mapping
    db.commit()
    return SyncFoldersOut(knowledge_base_id=kb_id, folders=cleaned)


def _process_sync_job_and_reindex(job_id: int | None, kb_id: int, factory) -> None:
    if job_id is not None:
        ingestion.process_job(job_id, factory)
    with factory() as db:
        try:
            indexing.build_index(db, kb_id)
        except Exception:  # noqa: BLE001
            pass


@router.post("/knowledge-bases/{kb_id}/sync", response_model=SyncResultOut)
def sync_kb_folders(
    kb_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    factory=Depends(get_session_factory),
) -> SyncResultOut:
    """扫描已绑定的本地目录，同路径变更推进文档版本，新文件增量导入并自动建索引（Spec 0019/0020）。"""
    if kb_service.get_kb(db, kb_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    folders = _read_all_sync_folders(db).get(str(kb_id), [])
    if not folders:
        return SyncResultOut(
            knowledge_base_id=kb_id,
            job_id=None,
            scanned_files=0,
            new_or_changed=0,
            skipped_unchanged=0,
        )

    existing_hashes = set(
        db.scalars(
            select(km.Document.content_hash).where(
                km.Document.knowledge_base_id == kb_id,
                km.Document.content_hash.is_not(None),
            )
        ).all()
    )
    existing_by_uri: dict[str, km.Document] = {
        src.source_uri: doc
        for src, doc in db.execute(
            select(km.DocumentSource, km.Document)
            .join(km.Document, km.Document.id == km.DocumentSource.document_id)
            .where(km.Document.knowledge_base_id == kb_id)
        ).all()
    }

    scanned = 0
    skipped = 0
    refreshed_versions = 0
    file_items: list[dict] = []
    seen_paths: set[str] = set()
    for folder in folders:
        folder_path = Path(folder).expanduser()
        if not folder_path.is_dir():
            continue
        for fpath in _expand_path(str(folder_path)):
            if fpath.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            r_path = str(fpath.resolve())
            if r_path in seen_paths:
                continue
            seen_paths.add(r_path)
            scanned += 1
            try:
                digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
            except OSError:
                continue
            uri = f"file://{r_path}"
            bound_doc = existing_by_uri.get(uri)
            if bound_doc is not None:
                if bound_doc.content_hash == digest:
                    skipped += 1
                else:
                    try:
                        res = maintenance.refresh_document(db, bound_doc)
                        if res.get("changed"):
                            refreshed_versions += 1
                            existing_hashes.add(digest)
                        else:
                            skipped += 1
                    except Exception:  # noqa: BLE001
                        pass
                continue
            if digest in existing_hashes:
                skipped += 1
                continue
            existing_hashes.add(digest)
            file_items.append(
                {
                    "source_uri": uri,
                    "file_name": fpath.name,
                    "mode": "reference",
                }
            )

    if not file_items and refreshed_versions == 0:
        return SyncResultOut(
            knowledge_base_id=kb_id,
            job_id=None,
            scanned_files=scanned,
            new_or_changed=0,
            skipped_unchanged=skipped,
        )

    job = ingestion.create_job(db, kb_id, file_items, [], []) if file_items else None
    background.add_task(_process_sync_job_and_reindex, job.id if job else None, kb_id, factory)
    return SyncResultOut(
        knowledge_base_id=kb_id,
        job_id=job.id if job else None,
        scanned_files=scanned,
        new_or_changed=len(file_items) + refreshed_versions,
        skipped_unchanged=skipped,
    )


@router.get("/ingestion-jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(km.IngestionJob, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    return job


@router.post("/ingestion-jobs/{job_id}/cancel", response_model=JobOut)
def cancel_ingestion_job(job_id: int, db: Session = Depends(get_db)):
    job = ingestion.cancel_job(db, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    return job


def _read_doc_tags_map(db: Session) -> dict[str, list[str]]:
    row = db.scalar(select(km.Setting).where(km.Setting.key == "doc_tags_map"))
    if row is None or not isinstance(row.value, dict):
        return {}
    return {str(k): [str(t) for t in v] for k, v in row.value.items() if isinstance(v, list)}


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    knowledge_base_id: int,
    q: str | None = None,
    tag: str | None = None,
    db: Session = Depends(get_db),
) -> list[dict]:
    stmt = select(km.Document).where(km.Document.knowledge_base_id == knowledge_base_id)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        stmt = stmt.where(km.Document.title.ilike(kw) | km.Document.file_name.ilike(kw))
    docs = list(db.scalars(stmt.order_by(km.Document.created_at.desc())))
    tags_map = _read_doc_tags_map(db)
    tag_kw = tag.strip().lower() if tag and tag.strip() else None
    out: list[dict] = []
    for d in docs:
        d_tags = tags_map.get(str(d.id), [])
        if tag_kw and tag_kw not in {t.lower() for t in d_tags}:
            continue
        item = DocumentOut.model_validate(d).model_dump()
        item["tags"] = d_tags
        out.append(item)
    return out


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document_endpoint(document_id: int, db: Session = Depends(get_db)) -> None:
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    kb_service.delete_document(db, doc)


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(document_id: int, db: Session = Depends(get_db)):
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    version = (
        db.get(km.DocumentVersion, doc.current_version_id)
        if doc.current_version_id
        else None
    )
    data = DocumentDetail.model_validate(doc).model_dump()
    tags_map = _read_doc_tags_map(db)
    data.update(
        tags=tags_map.get(str(doc.id), []),
        parse_status=version.parse_status if version else None,
        parse_warnings=version.parse_warnings if version else None,
        parser_name=version.parser_name if version else None,
        parser_version=version.parser_version if version else None,
    )
    return data


class DocTagsPayload(BaseModel):
    tags: list[str] = Field(default_factory=list)


@router.put("/documents/{document_id}/tags")
def set_document_tags(
    document_id: int, payload: DocTagsPayload, db: Session = Depends(get_db)
) -> dict:
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    cleaned = list(dict.fromkeys(t.strip()[:40] for t in payload.tags if t.strip()))[:12]
    tags_map = _read_doc_tags_map(db)
    tags_map[str(doc.id)] = cleaned
    row = db.scalar(select(km.Setting).where(km.Setting.key == "doc_tags_map"))
    if row is None:
        db.add(km.Setting(key="doc_tags_map", value=tags_map))
    else:
        row.value = tags_map
    db.commit()
    return {"document_id": doc.id, "tags": cleaned}


@router.get("/documents/{document_id}/reader")
def read_document_for_reader(document_id: int, db: Session = Depends(get_db)) -> dict:
    """为内置原文/PDF 阅读器返回完整章节片段序列及本地原文件路径信息（Spec 0020）。"""
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    src = db.scalar(
        select(km.DocumentSource)
        .where(km.DocumentSource.document_id == doc.id)
        .order_by(km.DocumentSource.id.desc())
    )
    stmt = select(km.Chunk).where(km.Chunk.document_id == doc.id)
    if doc.current_version_id is not None:
        stmt = stmt.where(km.Chunk.document_version_id == doc.current_version_id)
    all_chunks = list(db.scalars(stmt.order_by(km.Chunk.chunk_index.asc())))
    leaf_chunks = [c for c in all_chunks if not bool((c.metadata_ or {}).get("is_parent"))]
    raw_path = src.source_uri.removeprefix("file://") if src and src.source_type == "file" else None
    has_raw_pdf = bool(raw_path and raw_path.lower().endswith(".pdf") and Path(raw_path).is_file())
    return {
        "document_id": doc.id,
        "title": doc.title,
        "file_name": doc.file_name,
        "file_type": doc.file_type,
        "source_uri": src.source_uri if src else None,
        "local_path": raw_path if raw_path and Path(raw_path).is_file() else None,
        "has_raw_pdf": has_raw_pdf,
        "chunks": [
            {
                "id": c.id,
                "chunk_index": c.chunk_index,
                "title_path": c.title_path or [],
                "page_start": c.page_start,
                "page_end": c.page_end,
                "source_offset": c.source_offset or {},
                "content": c.content,
            }
            for c in (leaf_chunks or all_chunks)
        ],
    }


@router.get("/documents/{document_id}/raw")
def stream_raw_document_file(document_id: int, db: Session = Depends(get_db)):
    """安全流式输出授权知识库文档对应的本地原始文件（支持内嵌 PDF #page=N 预览，Spec 0020）。"""
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    src = db.scalar(
        select(km.DocumentSource)
        .where(km.DocumentSource.document_id == doc.id)
        .order_by(km.DocumentSource.id.desc())
    )
    if src and src.source_type == "file":
        raw_path = Path(src.snapshot_path or src.source_uri.removeprefix("file://")).expanduser()
        if raw_path.is_file():
            media = "application/pdf" if raw_path.suffix.lower() == ".pdf" else None
            return FileResponse(path=str(raw_path), media_type=media, content_disposition_type="inline")
    ver = db.get(km.DocumentVersion, doc.current_version_id) if doc.current_version_id else None
    return PlainTextResponse(maintenance._render_version_text(ver))


@router.get("/documents/{document_id}/versions/diff")
def get_document_versions_diff(
    document_id: int,
    from_version: int,
    to_version: int,
    db: Session = Depends(get_db),
) -> dict:
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    try:
        return maintenance.diff_document_versions(db, doc, from_version, to_version)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/documents/{document_id}/versions/{version_id}/rollback")
def rollback_document_version_endpoint(
    document_id: int, version_id: int, db: Session = Depends(get_db)
) -> dict:
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    try:
        return maintenance.rollback_document_version(db, doc, version_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/documents/{document_id}/outline", response_model=list[OutlineItem])
def get_outline(document_id: int, db: Session = Depends(get_db)) -> list[OutlineItem]:
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    version = (
        db.get(km.DocumentVersion, doc.current_version_id)
        if doc.current_version_id
        else None
    )
    blocks = (version.parsed_content or {}).get("blocks", []) if version else []
    return [
        OutlineItem(level=b["level"], text=b["text"], page=b.get("page"))
        for b in blocks
        if b.get("type") == "heading"
    ]


class ChunkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    document_version_id: int
    knowledge_base_id: int
    parent_chunk_id: int | None
    chunk_index: int
    content: str
    title_path: list | None
    page_start: int | None
    page_end: int | None
    token_count: int | None
    content_hash: str | None
    metadata: dict | None = Field(
        None, alias="metadata_", serialization_alias="metadata"
    )
    embedding_version: str | None


@router.get("/documents/{document_id}/chunks", response_model=list[ChunkOut])
def list_chunks(document_id: int, db: Session = Depends(get_db)) -> list[km.Chunk]:
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return list(
        db.scalars(
            select(km.Chunk)
            .where(km.Chunk.document_id == document_id)
            .order_by(km.Chunk.chunk_index)
        )
    )


@router.get("/chunks/{chunk_id}", response_model=ChunkOut)
def get_chunk(chunk_id: int, db: Session = Depends(get_db)) -> km.Chunk:
    chunk = db.get(km.Chunk, chunk_id)
    if chunk is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "chunk not found")
    return chunk


@router.get("/documents/{document_id}/versions")
def list_document_versions(document_id: int, db: Session = Depends(get_db)) -> list[dict]:
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return maintenance.list_document_versions(db, doc)


@router.post("/documents/{document_id}/refresh")
def refresh_document(document_id: int, db: Session = Depends(get_db)) -> dict:
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    try:
        return maintenance.refresh_document(db, doc)
    except FileNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.get("/documents/{document_id}/related")
def get_related_documents(document_id: int, db: Session = Depends(get_db)) -> list[dict]:
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    return maintenance.find_related_documents(db, doc)


@router.post("/documents/{document_id}/summarize", status_code=status.HTTP_201_CREATED)
def summarize_document(document_id: int, db: Session = Depends(get_db)):
    doc = db.get(km.Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "document not found")
    try:
        note = maintenance.summarize_document(db, doc)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return {
        "id": note.id,
        "knowledge_base_id": note.knowledge_base_id,
        "title": note.title,
        "content": note.content,
        "origin_type": note.origin_type,
        "tags": note.tags,
        "created_at": note.created_at,
    }
