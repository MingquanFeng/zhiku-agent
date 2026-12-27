"""记忆管理接口（M-13，PRD 19.4）。"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent.models import MemoryRecord
from backend.core.db import get_db

router = APIRouter(prefix="/api/v1/memories", tags=["memories"])


class MemoryCreate(BaseModel):
    memory_type: Literal["user", "learning", "research", "kb", "task"] = "user"
    knowledge_base_id: int | None = None
    key: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)
    enabled: bool = True


class MemoryUpdate(BaseModel):
    content: str | None = Field(default=None, min_length=1)
    enabled: bool | None = None


class MemoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    memory_type: str
    knowledge_base_id: int | None
    key: str
    content: str
    enabled: bool
    created_at: datetime
    updated_at: datetime


@router.post("", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
def create_memory(payload: MemoryCreate, db: Session = Depends(get_db)) -> MemoryRecord:
    mem = MemoryRecord(**payload.model_dump())
    db.add(mem)
    db.commit()
    db.refresh(mem)
    return mem


@router.get("", response_model=list[MemoryOut])
def list_memories(
    memory_type: str | None = None,
    knowledge_base_id: int | None = None,
    db: Session = Depends(get_db),
) -> list[MemoryRecord]:
    stmt = select(MemoryRecord).order_by(MemoryRecord.updated_at.desc(), MemoryRecord.id.desc())
    if memory_type is not None:
        stmt = stmt.where(MemoryRecord.memory_type == memory_type)
    if knowledge_base_id is not None:
        stmt = stmt.where(MemoryRecord.knowledge_base_id == knowledge_base_id)
    return list(db.scalars(stmt))


@router.patch("/{memory_id}", response_model=MemoryOut)
def update_memory(
    memory_id: int, payload: MemoryUpdate, db: Session = Depends(get_db)
) -> MemoryRecord:
    mem = db.get(MemoryRecord, memory_id)
    if mem is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "memory not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(mem, k, v)
    db.commit()
    db.refresh(mem)
    return mem


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(memory_id: int, db: Session = Depends(get_db)) -> None:
    mem = db.get(MemoryRecord, memory_id)
    if mem is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "memory not found")
    db.delete(mem)
    db.commit()
