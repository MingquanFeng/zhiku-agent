"""知识笔记管理接口（M-11，PRD 16.4/16.5）。

POST   /api/v1/notes       创建笔记（用户手动新建或从问答/研究沉淀）
GET    /api/v1/notes       笔记列表（按知识库/来源类型过滤）
PATCH  /api/v1/notes/{id}  更新笔记
DELETE /api/v1/notes/{id}  删除笔记
"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.db import get_db
from backend.knowledge import service as kb_service
from backend.notes.models import Note

router = APIRouter(prefix="/api/v1/notes", tags=["notes"])


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)
    knowledge_base_id: int | None = None
    run_id: int | None = None
    origin_type: Literal["user_note", "agent_summary", "agent_research"] = "user_note"
    tags: list[str] = Field(default_factory=list)
    source_citation_ids: list[int] = Field(default_factory=list)


class NoteUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    content: str | None = Field(default=None, min_length=1)
    tags: list[str] | None = None


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    knowledge_base_id: int | None
    run_id: int | None
    title: str
    content: str
    origin_type: str
    tags: list | None
    source_citation_ids: list | None
    created_at: datetime
    updated_at: datetime


@router.post("", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def create_note(payload: NoteCreate, db: Session = Depends(get_db)) -> Note:
    if payload.knowledge_base_id is not None:
        if kb_service.get_kb(db, payload.knowledge_base_id) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "knowledge base not found")
    note = Note(
        knowledge_base_id=payload.knowledge_base_id,
        run_id=payload.run_id,
        title=payload.title.strip(),
        content=payload.content,
        origin_type=payload.origin_type,
        tags=payload.tags,
        source_citation_ids=payload.source_citation_ids,
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


@router.get("", response_model=list[NoteOut])
def list_notes(
    knowledge_base_id: int | None = None,
    origin_type: str | None = None,
    tag: str | None = None,
    db: Session = Depends(get_db),
) -> list[Note]:
    stmt = select(Note).order_by(Note.updated_at.desc(), Note.id.desc())
    if knowledge_base_id is not None:
        stmt = stmt.where(Note.knowledge_base_id == knowledge_base_id)
    if origin_type is not None:
        stmt = stmt.where(Note.origin_type == origin_type)
    rows = list(db.scalars(stmt))
    if tag:
        rows = [n for n in rows if tag in (n.tags or [])]
    return rows


@router.patch("/{note_id}", response_model=NoteOut)
def update_note(
    note_id: int, payload: NoteUpdate, db: Session = Depends(get_db)
) -> Note:
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(note, k, v.strip() if k == "title" and isinstance(v, str) else v)
    db.commit()
    db.refresh(note)
    return note


@router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int, db: Session = Depends(get_db)) -> None:
    note = db.get(Note, note_id)
    if note is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "note not found")
    db.delete(note)
    db.commit()
