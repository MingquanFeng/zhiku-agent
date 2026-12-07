"""知识库接口（M-01，PRD 27.2）。

POST   /api/v1/knowledge-bases            创建
GET    /api/v1/knowledge-bases            列表（支持 keyword/include_archived）
GET    /api/v1/knowledge-bases/{id}       详情
PATCH  /api/v1/knowledge-bases/{id}       更新
DELETE /api/v1/knowledge-bases/{id}       删除
GET    /api/v1/knowledge-bases/{id}/stats 统计
"""

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend import indexing, knowledge
from backend.storage.db import get_db, get_session_factory

router = APIRouter(prefix="/api/v1/knowledge-bases", tags=["knowledge-bases"])


class KnowledgeBaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    icon: str | None = Field(default=None, max_length=100)
    storage_path: str | None = Field(default=None, max_length=1024)
    embedding_model_config: dict | None = None
    retrieval_config: dict | None = None
    rules: str | None = None


class KnowledgeBaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    icon: str | None = Field(default=None, max_length=100)
    storage_path: str | None = Field(default=None, max_length=1024)
    embedding_model_config: dict | None = None
    retrieval_config: dict | None = None
    rules: str | None = None
    is_archived: bool | None = None


class KnowledgeBaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    icon: str | None
    storage_path: str | None
    index_status: str
    embedding_model_config: dict | None
    retrieval_config: dict | None
    rules: str | None
    is_archived: bool
    document_count: int
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class KnowledgeBaseStats(BaseModel):
    document_count: int
    chunk_count: int
    last_document_at: datetime | None


def _get_or_404(db: Session, kb_id: int):
    kb = knowledge.service.get_kb(db, kb_id)
    if kb is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    return kb


@router.post(
    "", response_model=KnowledgeBaseOut, status_code=status.HTTP_201_CREATED
)
def create_kb(
    payload: KnowledgeBaseCreate, db: Session = Depends(get_db)
) -> knowledge.models.KnowledgeBase:
    return knowledge.service.create_kb(db, **payload.model_dump())


@router.get("", response_model=list[KnowledgeBaseOut])
def list_kbs(
    keyword: str | None = None,
    include_archived: bool = False,
    db: Session = Depends(get_db),
) -> list[knowledge.models.KnowledgeBase]:
    return knowledge.service.list_kbs(
        db, include_archived=include_archived, keyword=keyword
    )


@router.get("/{kb_id}", response_model=KnowledgeBaseOut)
def get_kb(kb_id: int, db: Session = Depends(get_db)) -> knowledge.models.KnowledgeBase:
    return _get_or_404(db, kb_id)


@router.patch("/{kb_id}", response_model=KnowledgeBaseOut)
def update_kb(
    kb_id: int, payload: KnowledgeBaseUpdate, db: Session = Depends(get_db)
) -> knowledge.models.KnowledgeBase:
    kb = _get_or_404(db, kb_id)
    fields = payload.model_dump(exclude_unset=True)
    return knowledge.service.update_kb(db, kb, fields)


@router.delete("/{kb_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_kb(kb_id: int, db: Session = Depends(get_db)) -> None:
    kb = _get_or_404(db, kb_id)
    knowledge.service.delete_kb(db, kb)


@router.get("/{kb_id}/stats", response_model=KnowledgeBaseStats)
def get_kb_stats(kb_id: int, db: Session = Depends(get_db)) -> dict:
    kb = _get_or_404(db, kb_id)
    return knowledge.service.get_kb_stats(db, kb)


class IndexVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int
    version: int
    embedding_model: str
    embedding_dim: int
    status: str
    chunk_count: int
    error: str | None
    created_at: datetime
    activated_at: datetime | None


class ReindexAccepted(BaseModel):
    """重建索引受理结果：异步执行，完成后 kb.index_status 更新为 indexed。"""

    index_version_id: int


@router.post("/{kb_id}/reindex", response_model=ReindexAccepted, status_code=202)
def reindex_kb(
    kb_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    factory=Depends(get_session_factory),
) -> ReindexAccepted:
    """重建知识库索引（M-05，PRD 27.2）：异步后台执行。"""
    _get_or_404(db, kb_id)
    try:
        index = indexing.service.create_index_job(db, kb_id)
    except indexing.IndexInProgressError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    background.add_task(indexing.service.run_index_job, index.id, factory)
    return ReindexAccepted(index_version_id=index.id)


@router.get("/{kb_id}/index-versions", response_model=list[IndexVersionOut])
def list_index_versions(
    kb_id: int, db: Session = Depends(get_db)
) -> list[indexing.models.IndexVersion]:
    _get_or_404(db, kb_id)
    from sqlalchemy import select

    return list(
        db.scalars(
            select(indexing.models.IndexVersion)
            .where(indexing.models.IndexVersion.knowledge_base_id == kb_id)
            .order_by(indexing.models.IndexVersion.version.desc())
        )
    )
