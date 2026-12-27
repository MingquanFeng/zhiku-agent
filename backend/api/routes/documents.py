"""文档导入与查询接口（M-02/M-03，PRD 27.3）。

POST /api/v1/documents/import          导入文档（异步任务）
GET  /api/v1/documents                 文档列表（按知识库过滤）
GET  /api/v1/documents/{id}            文档详情（含解析状态）
GET  /api/v1/documents/{id}/outline    文档目录（标题层级）
GET  /api/v1/ingestion-jobs/{job_id}   导入任务状态
"""

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.db import get_db, get_session_factory
from backend.knowledge import ingestion, maintenance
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
            "no importable files found (supported: md/txt/pdf)",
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


def _expand_path(path_str: str) -> list[Path]:
    """单文件或文件夹递归展开（PRD 5.3）。

    不存在的路径也返回为单项，导入处理时报错（PRD 5.5：单文件失败不影响整批）。
    """
    path = Path(path_str).expanduser()
    if path.is_dir():
        return sorted(p for p in path.rglob("*") if p.is_file())
    return [path]


@router.get("/ingestion-jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(km.IngestionJob, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    return job


@router.get("/documents", response_model=list[DocumentOut])
def list_documents(
    knowledge_base_id: int, db: Session = Depends(get_db)
) -> list[km.Document]:
    return list(
        db.scalars(
            select(km.Document)
            .where(km.Document.knowledge_base_id == knowledge_base_id)
            .order_by(km.Document.created_at.desc())
        )
    )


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
    data.update(
        parse_status=version.parse_status if version else None,
        parse_warnings=version.parse_warnings if version else None,
        parser_name=version.parser_name if version else None,
        parser_version=version.parser_version if version else None,
    )
    return data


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
