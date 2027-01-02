"""历史问答会话查询与管理接口（Spec 0018）。

GET    /api/v1/sessions       列出历史会话（按更新时间倒序）
GET    /api/v1/sessions/{id}  获取会话详情及历史问答轮次（含引用）
DELETE /api/v1/sessions/{id}  删除历史会话
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.agent.models import AgentRun, Citation, SessionRecord
from backend.api.routes.runs import RunOut, _to_run_out
from backend.core.db import get_db

router = APIRouter(prefix="/api/v1/sessions", tags=["sessions"])


class SessionBriefOut(BaseModel):
    id: int
    title: str
    knowledge_base_ids: list[int]
    turn_count: int
    created_at: datetime
    updated_at: datetime


class SessionDetailOut(SessionBriefOut):
    runs: list[RunOut]


@router.get("", response_model=list[SessionBriefOut])
def list_sessions(
    knowledge_base_id: int | None = None,
    limit: int = 50,
    db: Session = Depends(get_db),
) -> list[SessionBriefOut]:
    rows = list(
        db.scalars(
            select(SessionRecord)
            .order_by(SessionRecord.updated_at.desc(), SessionRecord.id.desc())
            .limit(max(1, min(limit, 200)) if knowledge_base_id is None else 500)
        )
    )
    if knowledge_base_id is not None:
        rows = [s for s in rows if knowledge_base_id in (s.knowledge_base_ids or [])][
            : max(1, min(limit, 200))
        ]
    if not rows:
        return []
    session_ids = [s.id for s in rows]
    counts = dict(
        db.execute(
            select(AgentRun.session_id, func.count(AgentRun.id))
            .where(AgentRun.session_id.in_(session_ids))
            .group_by(AgentRun.session_id)
        ).all()
    )
    return [
        SessionBriefOut(
            id=s.id,
            title=s.title or f"会话 #{s.id}",
            knowledge_base_ids=list(s.knowledge_base_ids or []),
            turn_count=int(counts.get(s.id, 0)),
            created_at=s.created_at,
            updated_at=s.updated_at,
        )
        for s in rows
    ]


@router.get("/{session_id}", response_model=SessionDetailOut)
def get_session_detail(session_id: int, db: Session = Depends(get_db)) -> SessionDetailOut:
    session = db.get(SessionRecord, session_id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"session {session_id} not found")
    runs = list(
        db.scalars(
            select(AgentRun)
            .where(AgentRun.session_id == session_id)
            .order_by(AgentRun.created_at.asc(), AgentRun.id.asc())
        )
    )
    run_ids = [r.id for r in runs]
    cits_by_run: dict[int, list[Citation]] = {rid: [] for rid in run_ids}
    if run_ids:
        all_cits = list(
            db.scalars(
                select(Citation)
                .where(Citation.run_id.in_(run_ids))
                .order_by(Citation.run_id, Citation.citation_index)
            )
        )
        for c in all_cits:
            cits_by_run.setdefault(c.run_id, []).append(c)

    return SessionDetailOut(
        id=session.id,
        title=session.title or f"会话 #{session.id}",
        knowledge_base_ids=list(session.knowledge_base_ids or []),
        turn_count=len(runs),
        created_at=session.created_at,
        updated_at=session.updated_at,
        runs=[_to_run_out(r, cits_by_run.get(r.id, [])) for r in runs],
    )


@router.delete("/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: int, db: Session = Depends(get_db)) -> None:
    session = db.get(SessionRecord, session_id)
    if session is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"session {session_id} not found")
    db.delete(session)
    db.commit()
