"""Knowledge Agent 执行运行时（M-07/M-16，PRD 第 11/23 章）。

包含硬编码 max_steps 上限、工具调用/模型调用可观测记录与统一 SSE 事件流构建。
"""

import json
import re
import threading
import time
import uuid
from collections.abc import Callable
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
from backend.core import secrets
from backend.core.config import apply_runtime_overrides, get_settings
from backend.core.llm import (
    LLMClient,
    LocalExtractiveLLMClient,
    OpenAICompatibleLLMClient,
    get_llm_client,
)
from backend.knowledge.embedding import is_kb_local_only, is_loopback_url
from backend.knowledge.models import Chunk, Document, KnowledgeBase, Setting, utcnow
from backend.knowledge.retrieval import KnowledgeBaseNotFoundError, RetrievalHit


class SessionNotFoundError(ValueError):
    """指定的会话不存在。"""


class RunNotFoundError(ValueError):
    """指定的执行任务不存在。"""


class RunCancelledError(RuntimeError):
    """任务已被用户协作式取消。"""


_CANCEL_LOCK = threading.Lock()
_CANCELLED_RUN_IDS: set[int] = set()
_PRONOUN_RE = re.compile(r"(它|这|那|其|上述|前面|上面|后者|前者|这个|那个|它们|优缺点|如何解决|怎么用|为什么)")
_AT_DOC_RE = re.compile(r"@([^\s@，,。？?！!]{2,60})")


def _mark_cancelled(run_id: int) -> None:
    with _CANCEL_LOCK:
        _CANCELLED_RUN_IDS.add(run_id)


def _is_cancelled(run_id: int) -> bool:
    with _CANCEL_LOCK:
        return run_id in _CANCELLED_RUN_IDS


def _resolve_mention_doc_ids(
    db: Session, query: str, kb_ids: list[int], explicit_doc_ids: list[int] | None
) -> tuple[str, list[int] | None]:
    """解析提问中的 `@文档名` 并与显式 document_ids 合并，支持 NotebookLM 式定向单篇精读（Spec 0020）。"""
    matched_ids: list[int] = list(explicit_doc_ids or [])
    mentions = _AT_DOC_RE.findall(query)
    cleaned_query = query
    if mentions:
        docs = list(
            db.scalars(select(Document).where(Document.knowledge_base_id.in_(kb_ids)))
        )
        for m in mentions:
            low = m.lower()
            found = [
                d.id
                for d in docs
                if low in (d.title or "").lower() or low in (d.file_name or "").lower()
            ]
            if found:
                for fid in found:
                    if fid not in matched_ids:
                        matched_ids.append(fid)
                cleaned_query = cleaned_query.replace(f"@{m}", f"《{m}》")
    return cleaned_query.strip() or query, (matched_ids or None)


def _rewrite_followup_query(
    query: str,
    history_msgs: list[dict[str, str]],
    client: LLMClient | None,
) -> str:
    """多轮追问指代消解改写（Spec 0020）：将含代词的追问还原为独立可检索查询。"""
    if not history_msgs:
        return query
    needs_rewrite = len(query.strip()) <= 14 or bool(_PRONOUN_RE.search(query))
    if not needs_rewrite:
        return query
    prev_user_queries = [m["content"] for m in history_msgs if m.get("role") == "user"]
    if not prev_user_queries:
        return query
    last_topic = prev_user_queries[-1][:80]
    if isinstance(client, OpenAICompatibleLLMClient):
        try:
            res = client.chat(
                [
                    {
                        "role": "system",
                        "content": "请结合上一轮对话主题，将用户的追问改写为一句独立、完整的知识库检索语句。只输出改写后的检索语句本身，不要解释。",
                    },
                    {"role": "user", "content": f"上一轮问题：{last_topic}\n当前追问：{query}"},
                ],
                temperature=0.0,
                max_tokens=120,
            )
            rewritten = res.content.strip().strip('"').strip("'")
            if 2 <= len(rewritten) <= 200:
                return rewritten
        except Exception:  # noqa: BLE001
            pass
    return f"{last_topic} {query}"


def _llm_plan_research_subqueries(
    query: str, max_items: int, client: LLMClient | None
) -> list[str]:
    """优先使用 LLM 动态规划结构化研究子任务，离线或失败时平滑回退规则拆分（Spec 0020）。"""
    if isinstance(client, OpenAICompatibleLLMClient):
        try:
            res = client.chat(
                [
                    {
                        "role": "system",
                        "content": (
                            f"你是深度研究规划器。请将用户的研究课题拆分为 2 到 {max_items} 个互不重叠、可直接用于检索知识库的具体子问题。"
                            '严格按 JSON 数组格式输出，例如：["子问题1", "子问题2"]，不要输出其他文字。'
                        ),
                    },
                    {"role": "user", "content": query},
                ],
                temperature=0.1,
                max_tokens=300,
            )
            raw = res.content.strip()
            m = re.search(r"\[.*\]", raw, re.DOTALL)
            if m:
                arr = json.loads(m.group(0))
                if isinstance(arr, list):
                    valid = [str(x).strip() for x in arr if str(x).strip()]
                    if valid:
                        return valid[: max(1, max_items)]
        except Exception:  # noqa: BLE001
            pass
    return _plan_research_subqueries(query, max_items)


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


_OVERVIEW_SCOPE_RE = re.compile(
    r"(知识库|当前库|这个库|这些资料|全部文档|所有文档|整体|核心脉络|知识体系|主要内容|目录|全貌)"
)
_OVERVIEW_ACTION_RE = re.compile(
    r"(总结|概览|概括|介绍|解释|梳理|整理|有哪些|包含什么|讲了什么|有什么|脉络|框架|要点|主题)"
)


def _is_kb_overview_query(query: str) -> bool:
    """识别针对整个知识库的概览/总结类元提问，避免具体实体问题误触发。"""
    q = query.strip()
    return bool(_OVERVIEW_SCOPE_RE.search(q) and _OVERVIEW_ACTION_RE.search(q))


def _sample_kb_overview(
    db: Session,
    knowledge_base_ids: list[int],
    *,
    sample_chunks: int = 8,
    catalog_limit: int = 30,
) -> tuple[list[RetrievalHit], str]:
    """均匀采样知识库真实文档首段分块并生成目录概览，严格绑定真实 chunk_id。"""
    kbs = list(
        db.scalars(select(KnowledgeBase).where(KnowledgeBase.id.in_(knowledge_base_ids)))
    )
    docs = list(
        db.scalars(
            select(Document)
            .where(Document.knowledge_base_id.in_(knowledge_base_ids))
            .order_by(Document.id.asc())
        )
    )
    if not docs:
        return [], ""

    def even_sample(items: list[Document], k: int) -> list[Document]:
        if len(items) <= k:
            return items
        step = (len(items) - 1) / max(1, k - 1)
        return [items[round(i * step)] for i in range(k)]

    sampled_docs = even_sample(docs, sample_chunks)
    hits: list[RetrievalHit] = []
    for idx, doc in enumerate(sampled_docs):
        chunk = db.scalar(
            select(Chunk)
            .where(Chunk.document_id == doc.id)
            .order_by(Chunk.chunk_index.asc())
            .limit(1)
        )
        if chunk is None or not chunk.content.strip():
            continue
        hits.append(
            RetrievalHit(
                chunk_id=chunk.id,
                document_id=doc.id,
                document_version_id=chunk.document_version_id,
                knowledge_base_id=doc.knowledge_base_id,
                content=chunk.content,
                title_path=chunk.title_path or [doc.title],
                source_location={
                    "document_title": doc.title,
                    "chunk_index": chunk.chunk_index,
                    "page_start": chunk.page_start,
                    "page_end": chunk.page_end,
                },
                retrieval_method="overview_sample",
                retrieval_score=round(0.65 - idx * 0.02, 4),
            )
        )

    kb_names = "、".join(k.name for k in kbs) or "当前知识库"
    catalog_docs = even_sample(docs, catalog_limit)
    catalog_titles = "、".join(d.title for d in catalog_docs)
    catalog_text = (
        f"知识库目录概览：当前范围「{kb_names}」共收录 {len(docs)} 篇文档，"
        f"代表性文档标题包括：{catalog_titles}。"
    )
    return hits, catalog_text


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
    retrieval_method: str = "hybrid",
    document_ids: list[int] | None = None,
    llm_client: LLMClient | None = None,
    on_stage: Callable[[str, str], None] | None = None,
    on_token: Callable[[str], None] | None = None,
) -> RunResult:
    """执行一次 Knowledge Agent 问答任务并持久化全链路状态。"""
    override_row = db.execute(
        select(Setting).where(Setting.key == "runtime_overrides")
    ).scalar_one_or_none()
    settings = apply_runtime_overrides(
        get_settings(),
        override_row.value if override_row else None,
        keychain_api_key=secrets.get_llm_api_key(),
    )
    _validate_kbs(db, knowledge_base_ids)
    cleaned_query, scoped_doc_ids = _resolve_mention_doc_ids(
        db, query, knowledge_base_ids, document_ids
    )
    kbs_objs = list(
        db.scalars(select(KnowledgeBase).where(KnowledgeBase.id.in_(knowledge_base_ids)))
    )
    any_local_only = any(is_kb_local_only(k) for k in kbs_objs)
    active_client = llm_client or get_llm_client(settings)
    local_privacy_enforced = False
    if (
        any_local_only
        and llm_client is None
        and active_client.provider == "openai"
        and not is_loopback_url(settings.llm_base_url)
    ):
        active_client = LocalExtractiveLLMClient()
        local_privacy_enforced = True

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

    toolbox = KnowledgeToolbox(
        db, knowledge_base_ids, allowed_document_ids=scoped_doc_ids
    )
    collected_hits: list[RetrievalHit] = []

    def notify_stage(stage: str, label: str) -> None:
        if on_stage:
            on_stage(stage, label)

    def check_cancelled() -> None:
        if _is_cancelled(run.id):
            raise RunCancelledError("任务已由用户取消")

    try:
        if local_privacy_enforced:
            emit(
                "privacy.local_lock_enforced",
                {"reason": "知识库已开启纯本地隐私锁，禁止向非本地云端模型发送片段"},
            )
        if scoped_doc_ids:
            emit("scope.documents_pinned", {"document_ids": scoped_doc_ids})

        search_query = _rewrite_followup_query(cleaned_query, history_msgs, active_client)
        if search_query != cleaned_query:
            emit("query.rewritten", {"original": query, "rewritten": search_query})

        notify_stage("retrieving", "正在检索知识库并构建证据上下文...")
        check_cancelled()
        if mode == "research":
            subqueries = _llm_plan_research_subqueries(
                search_query, max_items=min(step_limit, 4), client=active_client
            )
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
                check_cancelled()
                if run.steps_used >= step_limit:
                    break
                notify_stage("retrieving", f"正在研究子课题 ({idx + 1}/{len(subqueries)})：{sub_q[:28]}...")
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
            # 第 1 步：主检索
            emit("retrieval.started", {"query": search_query, "method": retrieval_method})
            t0 = time.perf_counter()
            hits = toolbox.search_knowledge(search_query, method=retrieval_method, top_k=5)
            lat = round((time.perf_counter() - t0) * 1000, 2)
            run.steps_used += 1
            _record_tool(
                db,
                run_id=run.id,
                tool_name="search_knowledge",
                arguments={"query": search_query, "method": retrieval_method, "top_k": 5},
                hits=hits,
                latency_ms=lat,
            )
            collected_hits.extend(hits)
            emit("retrieval.completed", {"hit_count": len(hits), "latency_ms": lat})

            # 第 2 步（有限补充检索/扩展）：仅 1 条命中且未达 max_steps 时扩展相邻片段
            if len(collected_hits) == 1 and run.steps_used < step_limit:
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

            # 原生 Tool-Calling ReAct 自主补充检索（当证据不足或需查目录/章节/图谱且未达步数上限时，Spec 0020）
            needs_agentic_loop = (
                isinstance(active_client, OpenAICompatibleLLMClient)
                and run.steps_used < step_limit
                and (
                    len(collected_hits) < 2
                    or any(k in cleaned_query for k in ("目录", "大纲", "哪几章", "图谱", "对比", "区别", "冲突"))
                )
            )
            if needs_agentic_loop:
                react_msgs: list[dict] = [
                    {
                        "role": "system",
                        "content": (
                            "你是知识库检索规划 Agent。当前初步检索到的证据较少或需要查看目录/章节/图谱。"
                            "请按需调用工具补充证据；若已有信息足够则直接结束工具调用。"
                        ),
                    },
                    {
                        "role": "user",
                        "content": f"问题：{cleaned_query}\n当前已命中片段数：{len(collected_hits)}",
                    },
                ]
                while run.steps_used < step_limit:
                    check_cancelled()
                    notify_stage("planning", f"Agent 正在自主规划补充检索（步数 {run.steps_used}/{step_limit}）...")
                    try:
                        step_res = active_client.chat(
                            react_msgs,
                            temperature=0.0,
                            max_tokens=400,
                            tools=toolbox.tool_schemas(),
                        )
                    except Exception:  # noqa: BLE001
                        break
                    if not step_res.tool_calls:
                        break
                    react_msgs.append(
                        {
                            "role": "assistant",
                            "content": step_res.content or "",
                            "tool_calls": step_res.tool_calls,
                        }
                    )
                    for tc in step_res.tool_calls:
                        tc_id = str(tc.get("id") or uuid.uuid4())
                        fn_obj = tc.get("function") or {}
                        fn_name = str(fn_obj.get("name") or "")
                        raw_args = fn_obj.get("arguments") or "{}"
                        try:
                            parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                        except Exception:  # noqa: BLE001
                            parsed_args = {}
                        t_start = time.perf_counter()
                        receipt_json, extra_hits = toolbox.dispatch_tool(fn_name, parsed_args)
                        t_lat = round((time.perf_counter() - t_start) * 1000, 2)
                        run.steps_used += 1
                        _record_tool(
                            db,
                            run_id=run.id,
                            tool_name=fn_name or "unknown",
                            arguments=parsed_args,
                            hits=extra_hits,
                            latency_ms=t_lat,
                        )
                        if extra_hits:
                            collected_hits = _dedupe_hits([*collected_hits, *extra_hits])
                        emit(
                            "tool.completed",
                            {"tool": fn_name, "hit_count": len(extra_hits), "latency_ms": t_lat},
                        )
                        # 严格回填 tool 回执，100% 防止后续请求报 400
                        react_msgs.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc_id,
                                "content": receipt_json,
                            }
                        )
                        if run.steps_used >= step_limit:
                            break

        # Small-to-Big：为命中的细粒度子块自动融合适中长度的父章节上下文
        if collected_hits:
            collected_hits = _dedupe_hits(toolbox.expand_hits_with_parents(collected_hits))

        # 全局概览类问题兜底：均匀采样真实文档首段分块与目录概览，解决元问题词 0 命中盲区
        overview_catalog = ""
        if _is_kb_overview_query(query):
            sample_hits, overview_catalog = _sample_kb_overview(db, knowledge_base_ids)
            if sample_hits:
                collected_hits = _dedupe_hits([*collected_hits, *sample_hits])
                emit(
                    "overview.sampled",
                    {
                        "sampled_chunks": len(sample_hits),
                        "total_hits": len(collected_hits),
                    },
                )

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
            if on_token:
                on_token(answer)
        else:
            check_cancelled()
            client = active_client
            catalog_prefix = f"{overview_catalog}\n\n" if overview_catalog else ""
            doc_diversity = len({it.hit.document_id for it in built.items})
            conflict_hint = (
                "（注意：证据来自多篇不同文档，若不同文档存在观点、版本或数据差异，请明确列出各自观点并分别标注引用编号，切勿抹平冲突。）\n"
                if doc_diversity >= 2
                else ""
            )
            user_prompt = (
                f"用户问题：{cleaned_query}\n\n"
                f"{catalog_prefix}"
                f"知识证据：\n{built.text}\n\n"
                f"{conflict_hint}"
                "请仅依据上述知识证据回答，并在句末标注对应编号（如 [1]）。"
            )
            system_prompt = RESEARCH_SYSTEM_PROMPT if mode == "research" else QA_SYSTEM_PROMPT
            kb_rules = [f"【{k.name}规则】{k.rules.strip()}" for k in kbs_objs if k.rules and k.rules.strip()]
            if kb_rules:
                system_prompt = f"{system_prompt}\n知识库专属规则：\n" + "\n".join(kb_rules) + "\n"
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
            notify_stage("generating", "正在生成回答...")
            if on_token is not None:
                streaming_started = False

                def _handle_delta(piece: str) -> None:
                    nonlocal streaming_started
                    check_cancelled()
                    if not streaming_started:
                        streaming_started = True
                        notify_stage("streaming", "正在输出回答...")
                    on_token(piece)

                llm_res = client.stream_chat(
                    messages,
                    on_delta=_handle_delta,
                    on_reasoning=lambda: notify_stage("thinking", "模型正在深度思考..."),
                )
            else:
                llm_res = client.chat(messages)
            answer = llm_res.content.strip()
            if not answer and llm_res.finish_reason == "length":
                # 推理模型（如 step-5 / DeepSeek-R1）思维链耗尽额度时，自动扩容并要求精简思考后重试一次
                notify_stage("generating", "模型思考较长，正在自动扩展输出长度重试...")
                retry_messages = [
                    *messages[:-1],
                    {
                        "role": "user",
                        "content": f"{messages[-1]['content']}\n\n请直接输出简洁、结构化的最终回答与 [n] 引用编号，避免冗长内部推演。",
                    },
                ]
                if on_token is not None:
                    llm_res = client.stream_chat(
                        retry_messages,
                        max_tokens=262144,
                        on_delta=_handle_delta,
                        on_reasoning=lambda: notify_stage("thinking", "模型正在精简思考..."),
                    )
                else:
                    llm_res = client.chat(retry_messages, max_tokens=262144)
                answer = llm_res.content.strip()
            if not answer:
                if llm_res.finish_reason == "length":
                    answer = "模型生成达到输出长度上限（未输出正文），请重试或更换响应更快的模型。"
                else:
                    answer = "模型未返回有效回答内容，请稍后重试。"
                if on_token:
                    on_token(answer)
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
                    "faithfulness_score": (cit.locator or {}).get("faithfulness_score"),
                    "verified": (cit.locator or {}).get("verified"),
                },
            )
        if citations:
            verified_cnt = sum(1 for c in citations if (c.locator or {}).get("verified", True))
            emit(
                "citations.verified",
                {"total": len(citations), "verified": verified_cnt},
            )

        check_cancelled()
        db.refresh(run)
        if run.status == "cancelled" or _is_cancelled(run.id):
            raise RunCancelledError("任务已由用户取消")

        emit("message.delta", {"content": answer})
        run.status = "completed"
        run.final_answer = answer
        run.finished_at = utcnow()
        emit("run.completed", {"status": "completed", "steps_used": run.steps_used})
        run.events_log = events
        db.commit()
        db.refresh(run)
        return RunResult(run=run, session=session, citations=citations)

    except RunCancelledError:
        run.status = "cancelled"
        run.finished_at = utcnow()
        emit("run.cancelled", {"status": "cancelled"})
        run.events_log = events
        db.commit()
        db.refresh(run)
        return RunResult(run=run, session=session, citations=[])

    except Exception as exc:  # noqa: BLE001
        run.status = "failed"
        run.error = str(exc)[:2000]
        run.finished_at = utcnow()
        emit("run.failed", {"error": run.error})
        run.events_log = events
        db.commit()
        raise


def cancel_run(db: Session, run_id: int) -> AgentRun:
    """协作式取消执行任务，确保流式工作线程不会覆盖为 completed（PRD 27.5 / Spec 0020）。"""
    run = db.get(AgentRun, run_id)
    if run is None:
        raise RunNotFoundError(f"run {run_id} not found")
    _mark_cancelled(run_id)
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


def resume_run(db: Session, run_id: int) -> RunResult:
    """恢复已取消或失败的任务重新执行（PRD 27.5 / Spec 0020）。"""
    old_run = db.get(AgentRun, run_id)
    if old_run is None:
        raise RunNotFoundError(f"run {run_id} not found")
    return execute_qa_run(
        db,
        query=old_run.query,
        knowledge_base_ids=list(old_run.knowledge_base_ids or []),
        session_id=old_run.session_id,
        mode=old_run.mode,
        max_steps=old_run.max_steps,
    )
