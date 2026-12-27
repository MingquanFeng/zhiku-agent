"""Agent 执行与 SSE 事件流接口（M-07/M-16，PRD 27.5）。

POST /api/v1/runs              创建并执行 Agent 问答任务
GET  /api/v1/runs/{id}         获取任务状态、回答与引用
GET  /api/v1/runs/{id}/events  获取 SSE 事件流（支持 after_sequence 补发）
POST /api/v1/runs/{id}/cancel  取消任务
"""

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent.models import AgentRun, Citation
from backend.agent.runtime import (
    RunNotFoundError,
    SessionNotFoundError,
    cancel_run,
    execute_qa_run,
)
from backend.core.db import get_db
from backend.core.llm import LLMError
from backend.knowledge.retrieval import KnowledgeBaseNotFoundError

router = APIRouter(prefix="/api/v1/runs", tags=["runs"])


class CreateRunRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    knowledge_base_ids: list[int] = Field(min_length=1)
    session_id: int | None = None
    mode: Literal["qa", "research"] = "qa"
    max_steps: int | None = Field(default=None, ge=1, le=10)


class CitationBriefOut(BaseModel):
    id: int
    citation_index: int
    chunk_id: int | None
    document_id: int | None
    document_version_id: int | None
    quote: str
    locator: dict


class RunOut(BaseModel):
    id: int
    session_id: int
    knowledge_base_ids: list[int]
    query: str
    mode: str
    status: str
    max_steps: int
    steps_used: int
    answer: str | None
    error: str | None
    citations: list[CitationBriefOut]


def _to_run_out(run: AgentRun, citations: list[Citation]) -> RunOut:
    return RunOut(
        id=run.id,
        session_id=run.session_id,
        knowledge_base_ids=list(run.knowledge_base_ids or []),
        query=run.query,
        mode=run.mode,
        status=run.status,
        max_steps=run.max_steps,
        steps_used=run.steps_used,
        answer=run.final_answer,
        error=run.error,
        citations=[
            CitationBriefOut(
                id=c.id,
                citation_index=c.citation_index,
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                document_version_id=c.document_version_id,
                quote=c.quote,
                locator=dict(c.locator or {}),
            )
            for c in citations
        ],
    )


@router.post("", response_model=RunOut, status_code=status.HTTP_201_CREATED)
def create_run(payload: CreateRunRequest, db: Session = Depends(get_db)) -> RunOut:
    """创建并执行 Knowledge Agent 问答任务（M-07，PRD 27.5）。"""
    try:
        res = execute_qa_run(
            db,
            query=payload.query,
            knowledge_base_ids=payload.knowledge_base_ids,
            session_id=payload.session_id,
            mode=payload.mode,
            max_steps=payload.max_steps,
        )
    except (KnowledgeBaseNotFoundError, SessionNotFoundError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except LLMError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    return _to_run_out(res.run, res.citations)


@router.get("/{run_id}", response_model=RunOut)
def get_run(run_id: int, db: Session = Depends(get_db)) -> RunOut:
    """获取任务状态与结果（M-07，PRD 27.5）。"""
    run = db.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"run {run_id} not found")
    citations = (
        db.execute(
            select(Citation)
            .where(Citation.run_id == run_id)
            .order_by(Citation.citation_index)
        )
        .scalars()
        .all()
    )
    return _to_run_out(run, citations)


@router.get("/{run_id}/events")
def stream_run_events(
    run_id: int,
    after_sequence: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """获取任务 SSE 事件流（M-16，PRD 23.3/27.5）。"""
    run = db.get(AgentRun, run_id)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"run {run_id} not found")
    events = [
        ev for ev in (run.events_log or []) if int(ev.get("sequence", 0)) > after_sequence
    ]

    def event_iter():
        for ev in events:
            seq = ev.get("sequence", 0)
            etype = ev.get("event_type", "message")
            data = json.dumps(ev, ensure_ascii=False)
            yield f"id: {seq}\nevent: {etype}\ndata: {data}\n\n"

    return StreamingResponse(event_iter(), media_type="text/event-stream")


@router.post("/{run_id}/cancel", response_model=RunOut)
def cancel_run_endpoint(run_id: int, db: Session = Depends(get_db)) -> RunOut:
    """取消执行任务（M-07，PRD 27.5）。"""
    try:
        run = cancel_run(db, run_id)
    except RunNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    citations = (
        db.execute(
            select(Citation)
            .where(Citation.run_id == run_id)
            .order_by(Citation.citation_index)
        )
        .scalars()
        .all()
    )
    return _to_run_out(run, citations)
