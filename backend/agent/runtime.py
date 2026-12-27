"""Knowledge Agent 执行运行时（M-07/M-16，PRD 第 11/23 章）。

包含硬编码 max_steps 上限、工具调用/模型调用可观测记录与统一 SSE 事件流构建。
"""

import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent.citations import create_citations_for_answer
from backend.agent.context import build_knowledge_context
from backend.agent.models import (
    AgentRun,
    Citation,
    MemoryRecord,
    Message,
    ModelCallRecord,
    SessionRecord,
    ToolCallRecord,
)
from backend.agent.prompts import QA_SYSTEM_PROMPT, RESEARCH_SYSTEM_PROMPT
from backend.agent.tools import KnowledgeToolbox
from backend.core.config import apply_runtime_overrides, get_settings
from backend.core.llm import LLMClient, get_llm_client
from backend.knowledge.models import KnowledgeBase, Setting, utcnow
from backend.knowledge.retrieval import KnowledgeBaseNotFoundError, RetrievalHit


class SessionNotFoundError(ValueError):
    """指定的会话不存在。"""


class RunNotFoundError(ValueError):
    """指定的执行任务不存在。"""


@dataclass
class RunResult:
    run: AgentRun
    session: SessionRecord
    citations: list[Citation]


def _make_event(
    *,
    run_id: int,
    session_id: int,
    kb_ids: list[int],
    sequence: int,
    event_type: str,
    payload: dict,
) -> dict:
    """按 PRD 23.3 构建统一事件结构（严禁包含敏感凭据或隐藏推理）。"""
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "schema_version": "1.0",
        "run_id": run_id,
        "thread_id": session_id,
        "knowledge_base_id": kb_ids[0] if len(kb_ids) == 1 else None,
        "sequence": sequence,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
    }


def _validate_kbs(db: Session, kb_ids: list[int]) -> None:
    if not kb_ids:
        raise KnowledgeBaseNotFoundError("knowledge_base_ids must not be empty")
    found = set(
        db.execute(
            select(KnowledgeBase.id).where(KnowledgeBase.id.in_(kb_ids))
        ).scalars().all()
    )
    missing = [kid for kid in kb_ids if kid not in found]
    if missing:
        raise KnowledgeBaseNotFoundError(f"knowledge base(s) not found: {missing}")


def _record_tool(
    db: Session,
    *,
    run_id: int,
    tool_name: str,
    arguments: dict,
    hits: list[RetrievalHit],
    latency_ms: float,
) -> None:
    db.add(
        ToolCallRecord(
            run_id=run_id,
            tool_name=tool_name,
            arguments=arguments,
            status="ok",
            result_summary=f"hits={len(hits)}",
            latency_ms=latency_ms,
        )
    )


_SUBQUERY_SPLIT_RE = re.compile(r"[、，,；;？?]|以及|和|与|\bvs\b|\band\b", re.IGNORECASE)


def _plan_research_subqueries(query: str, max_items: int) -> list[str]:
    """将复杂研究问题拆分为受控子问题列表（M-08）。"""
    cleaned = re.sub(r"^(请|帮我)?(比较|对比|分析|总结|研究)\s*", "", query.strip())
    parts = [p.strip() for p in _SUBQUERY_SPLIT_RE.split(cleaned) if len(p.strip()) >= 2]
    subqueries: list[str] = [query.strip()]
    for part in parts:
        if part not in subqueries and len(subqueries) < max_items:
            subqueries.append(part)
    return subqueries[:max(1, max_items)]


def _dedupe_hits(hits: list[RetrievalHit]) -> list[RetrievalHit]:
    """跨子任务检索结果按 chunk_id 去重并保留更高得分。"""
    best: dict[int, RetrievalHit] = {}
    for hit in hits:
        prev = best.get(hit.chunk_id)
        if prev is None or hit.retrieval_score > prev.retrieval_score:
            best[hit.chunk_id] = hit
    return sorted(best.values(), key=lambda h: h.retrieval_score, reverse=True)


def execute_qa_run(
    db: Session,
    *,
    query: str,
    knowledge_base_ids: list[int],
    session_id: int | None = None,
    mode: str = "qa",
    max_steps: int | None = None,
    llm_client: LLMClient | None = None,
) -> RunResult:
    """执行一次 Knowledge Agent 问答任务并持久化全链路状态。"""
    override_row = db.execute(
        select(Setting).where(Setting.key == "runtime_overrides")
    ).scalar_one_or_none()
    settings = apply_runtime_overrides(
        get_settings(), override_row.value if override_row else None
    )
    _validate_kbs(db, knowledge_base_ids)

    if session_id is not None:
        session = db.get(SessionRecord, session_id)
        if session is None:
            raise SessionNotFoundError(f"session {session_id} not found")
    else:
        session = SessionRecord(
            title=query[:80],
            knowledge_base_ids=list(knowledge_base_ids),
        )
        db.add(session)
        db.flush()

    step_limit = max(1, min(max_steps or settings.agent_max_steps, 10))
    run = AgentRun(
        session_id=session.id,
        knowledge_base_ids=list(knowledge_base_ids),
        query=query,
        mode=mode,
        status="running",
        max_steps=step_limit,
        steps_used=0,
        events_log=[],
    )
    db.add(run)
    db.flush()

    # 读取历史消息（不含本轮）用于多轮上下文
    history_rows = db.execute(
        select(Message)
        .where(Message.session_id == session.id)
        .order_by(Message.id.desc())
        .limit(6)
    ).scalars().all()
    history_msgs = [
        {"role": m.role, "content": m.content} for m in reversed(history_rows)
    ]

    db.add(Message(session_id=session.id, run_id=run.id, role="user", content=query))
    db.commit()

    events: list[dict] = []

    def emit(event_type: str, payload: dict) -> None:
        events.append(
            _make_event(
                run_id=run.id,
                session_id=session.id,
                kb_ids=knowledge_base_ids,
                sequence=len(events) + 1,
                event_type=event_type,
                payload=payload,
            )
        )

    toolbox = KnowledgeToolbox(db, knowledge_base_ids)
    collected_hits: list[RetrievalHit] = []

    try:
        if mode == "research":
            subqueries = _plan_research_subqueries(query, max_items=min(step_limit, 3))
            emit(
                "research.planned",
                {
                    "sub_tasks": [
                        {"task_id": f"T{i + 1}", "question": q, "status": "pending"}
                        for i, q in enumerate(subqueries)
                    ]
                },
            )
            for idx, sub_q in enumerate(subqueries):
                if run.steps_used >= step_limit:
                    break
                emit("retrieval.started", {"task_id": f"T{idx + 1}", "query": sub_q, "method": "hybrid"})
                t0 = time.perf_counter()
                sub_hits = toolbox.search_knowledge(sub_q, method="hybrid", top_k=4)
                lat = round((time.perf_counter() - t0) * 1000, 2)
                run.steps_used += 1
                _record_tool(
                    db,
                    run_id=run.id,
                    tool_name="search_knowledge",
                    arguments={"task_id": f"T{idx + 1}", "query": sub_q, "method": "hybrid", "top_k": 4},
                    hits=sub_hits,
                    latency_ms=lat,
                )
                collected_hits.extend(sub_hits)
                emit(
                    "research.subtask.completed",
                    {"task_id": f"T{idx + 1}", "question": sub_q, "hit_count": len(sub_hits), "latency_ms": lat},
                )
            collected_hits = _dedupe_hits(collected_hits)
            if collected_hits and run.steps_used < step_limit:
                anchor_id = collected_hits[0].chunk_id
                t1 = time.perf_counter()
                extra = toolbox.get_related_chunks(anchor_id, window=1)
                lat1 = round((time.perf_counter() - t1) * 1000, 2)
                run.steps_used += 1
                _record_tool(
                    db,
                    run_id=run.id,
                    tool_name="get_related_chunks",
                    arguments={"chunk_id": anchor_id, "window": 1},
                    hits=extra,
                    latency_ms=lat1,
                )
                collected_hits = _dedupe_hits([*collected_hits, *extra])
                emit("tool.completed", {"tool": "get_related_chunks", "hit_count": len(extra)})
        else:
            # 第 1 步：主混合检索
            emit("retrieval.started", {"query": query, "method": "hybrid"})
            t0 = time.perf_counter()
            hits = toolbox.search_knowledge(query, method="hybrid", top_k=5)
            lat = round((time.perf_counter() - t0) * 1000, 2)
            run.steps_used += 1
            _record_tool(
                db,
                run_id=run.id,
                tool_name="search_knowledge",
                arguments={"query": query, "method": "hybrid", "top_k": 5},
                hits=hits,
                latency_ms=lat,
            )
            collected_hits.extend(hits)
            emit("retrieval.completed", {"hit_count": len(hits), "latency_ms": lat})

            # 第 2 步（有限补充检索/扩展）：证据稀少且未达 max_steps 时自动补充
            if len(collected_hits) < 2 and run.steps_used < step_limit:
                if len(collected_hits) == 1:
                    anchor_id = collected_hits[0].chunk_id
                    t1 = time.perf_counter()
                    extra = toolbox.get_related_chunks(anchor_id, window=1)
                    lat1 = round((time.perf_counter() - t1) * 1000, 2)
                    run.steps_used += 1
                    _record_tool(
                        db,
                        run_id=run.id,
                        tool_name="get_related_chunks",
                        arguments={"chunk_id": anchor_id, "window": 1},
                        hits=extra,
                        latency_ms=lat1,
                    )
                    collected_hits.extend(extra)
                    emit("tool.completed", {"tool": "get_related_chunks", "hit_count": len(extra)})
                else:
                    t1 = time.perf_counter()
                    kw_hits = toolbox.search_knowledge(query, method="keyword", top_k=5)
                    lat1 = round((time.perf_counter() - t1) * 1000, 2)
                    run.steps_used += 1
                    _record_tool(
                        db,
                        run_id=run.id,
                        tool_name="search_knowledge",
                        arguments={"query": query, "method": "keyword", "top_k": 5},
                        hits=kw_hits,
                        latency_ms=lat1,
                    )
                    collected_hits.extend(kw_hits)
                    emit("retrieval.completed", {"method": "keyword", "hit_count": len(kw_hits)})

        # M-10 上下文组装
        built = build_knowledge_context(
            collected_hits, token_budget=settings.context_token_budget
        )
        emit(
            "evidence.selected",
            {
                "selected_count": len(built.items),
                "used_tokens": built.used_tokens,
                "dropped_count": built.dropped_count,
            },
        )

        if not built.items:
            answer = "当前知识库中没有检索到足以支持回答的相关资料。"
        else:
            client = llm_client or get_llm_client(settings)
            user_prompt = (
                f"用户问题：{query}\n\n"
                f"知识证据：\n{built.text}\n\n"
                "请仅依据上述知识证据回答，并在句末标注对应编号（如 [1]）。"
            )
            system_prompt = RESEARCH_SYSTEM_PROMPT if mode == "research" else QA_SYSTEM_PROMPT
            active_memories = list(
                db.scalars(
                    select(MemoryRecord)
                    .where(
                        MemoryRecord.enabled.is_(True),
                        MemoryRecord.memory_type.in_(["user", "kb"]),
                    )
                    .order_by(MemoryRecord.id)
                    .limit(6)
                )
            )
            scoped_memories = [
                m
                for m in active_memories
                if m.knowledge_base_id is None or m.knowledge_base_id in knowledge_base_ids
            ]
            if scoped_memories:
                mem_lines = "\n".join(f"- {m.key}: {m.content}" for m in scoped_memories)
                system_prompt = f"{system_prompt}\n用户与知识库偏好记忆（非知识证据）：\n{mem_lines}\n"
            messages = [
                {"role": "system", "content": system_prompt},
                *history_msgs,
                {"role": "user", "content": user_prompt},
            ]
            llm_res = client.chat(messages)
            answer = llm_res.content.strip() or "当前知识库中资料不足。"
            db.add(
                ModelCallRecord(
                    run_id=run.id,
                    provider=llm_res.provider,
                    model=llm_res.model,
                    prompt_tokens=llm_res.prompt_tokens,
                    completion_tokens=llm_res.completion_tokens,
                    latency_ms=llm_res.latency_ms,
                )
            )

        assistant_msg = Message(
            session_id=session.id,
            run_id=run.id,
            role="assistant",
            content=answer,
        )
        db.add(assistant_msg)
        db.flush()

        # M-09 引用校验与落库
        citations = create_citations_for_answer(
            db,
            run_id=run.id,
            message_id=assistant_msg.id,
            answer=answer,
            context_items=built.items,
            allowed_kb_ids=knowledge_base_ids,
        )
        for cit in citations:
            emit(
                "citation.created",
                {
                    "citation_id": cit.id,
                    "citation_index": cit.citation_index,
                    "chunk_id": cit.chunk_id,
                    "document_id": cit.document_id,
                },
            )

        emit("message.delta", {"content": answer})
        run.status = "completed"
        run.final_answer = answer
        run.finished_at = utcnow()
        emit("run.completed", {"status": "completed", "steps_used": run.steps_used})
        run.events_log = events
        db.commit()
        db.refresh(run)
        return RunResult(run=run, session=session, citations=citations)

    except Exception as exc:  # noqa: BLE001
        run.status = "failed"
        run.error = str(exc)[:2000]
        run.finished_at = utcnow()
        emit("run.failed", {"error": run.error})
        run.events_log = events
        db.commit()
        raise


def cancel_run(db: Session, run_id: int) -> AgentRun:
    """取消执行任务（PRD 27.5）。"""
    run = db.get(AgentRun, run_id)
    if run is None:
        raise RunNotFoundError(f"run {run_id} not found")
    if run.status in {"pending", "running"}:
        run.status = "cancelled"
        run.finished_at = utcnow()
        logs = list(run.events_log or [])
        logs.append(
            _make_event(
                run_id=run.id,
                session_id=run.session_id,
                kb_ids=list(run.knowledge_base_ids or []),
                sequence=len(logs) + 1,
                event_type="run.cancelled",
                payload={"status": "cancelled"},
            )
        )
        run.events_log = logs
        db.commit()
        db.refresh(run)
    return run
