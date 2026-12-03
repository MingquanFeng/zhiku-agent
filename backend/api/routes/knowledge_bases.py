"""知识库接口（M-01，PRD 27.2）。

POST   /api/v1/knowledge-bases            创建
GET    /api/v1/knowledge-bases            列表（支持 keyword/include_archived）
GET    /api/v1/knowledge-bases/{id}       详情
PATCH  /api/v1/knowledge-bases/{id}       更新
DELETE /api/v1/knowledge-bases/{id}       删除
GET    /api/v1/knowledge-bases/{id}/stats 统计
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from backend import knowledge
from backend.storage.db import get_db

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
