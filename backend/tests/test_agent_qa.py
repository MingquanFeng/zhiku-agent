"""阶段二完整 RAG 问答闭环测试（M-07/M-09/M-10/M-16/LLM 网关）。"""

from backend.agent.citations import extract_used_indices
from backend.agent.context import build_knowledge_context
from backend.core.llm import OpenAICompatibleLLMClient, LLMError
from backend.knowledge.retrieval import RetrievalHit


def _seed_and_index(client, kb_id: int) -> int:
    """导入一份带标题结构的测试文档并构建索引，返回 document_id。"""
    resp = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [
                {
                    "title": "LangGraph 指南",
                    "content": (
                        "# 状态持久化\n"
                        "LangGraph 使用 Checkpointer 检查点机制保存图的执行状态，支持中断与恢复。\n\n"
                        "# 工具调用\n"
                        "Agent 通过绑定结构化 Tool Schema 调用外部检索与计算能力。"
                    ),
                }
            ],
        },
    )
    assert resp.status_code == 201
    reidx = client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")
    assert reidx.status_code == 202

    docs = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}").json()
    return docs[0]["id"]


def test_qa_run_citation_sse_and_history_stability(client, kb_id):
    doc_id = _seed_and_index(client, kb_id)

    # 1. 创建问答任务（默认 local 离线模型）
    run_resp = client.post(
        "/api/v1/runs",
        json={"query": "LangGraph 如何保存执行状态？", "knowledge_base_ids": [kb_id]},
    )
    assert run_resp.status_code == 201
    run_data = run_resp.json()
    assert run_data["status"] == "completed"
    assert run_data["steps_used"] >= 1
    assert "Checkpointer" in run_data["answer"]
    assert len(run_data["citations"]) >= 1

    run_id = run_data["id"]
    session_id = run_data["session_id"]
    cit_id = run_data["citations"][0]["id"]

    # 2. 多轮会话复用同一 session_id
    follow_resp = client.post(
        "/api/v1/runs",
        json={
            "query": "工具调用是怎么实现的？",
            "knowledge_base_ids": [kb_id],
            "session_id": session_id,
        },
    )
    assert follow_resp.status_code == 201
    assert follow_resp.json()["session_id"] == session_id

    # 3. 查询引用详情与原文定位
    cit_detail = client.get(f"/api/v1/citations/{cit_id}")
    assert cit_detail.status_code == 200
    detail = cit_detail.json()
    assert detail["available"] is True
    assert detail["document_id"] == doc_id
    assert detail["full_content"] is not None

    # 4. SSE 事件流与 after_sequence 断点补发
    sse_full = client.get(f"/api/v1/runs/{run_id}/events")
    assert sse_full.status_code == 200
    assert "text/event-stream" in sse_full.headers["content-type"]
    assert "event: retrieval.completed" in sse_full.text
    assert "event: run.completed" in sse_full.text

    sse_tail = client.get(f"/api/v1/runs/{run_id}/events?after_sequence=999")
    assert sse_tail.status_code == 200
    assert sse_tail.text == ""

    # 5. 删除原知识库（级联删除文档与片段）后，历史引用保留但明确标记不可用（PRD 14.6）
    del_resp = client.delete(f"/api/v1/knowledge-bases/{kb_id}")
    assert del_resp.status_code == 204
    stale_cit = client.get(f"/api/v1/citations/{cit_id}")
    assert stale_cit.status_code == 200
    assert stale_cit.json()["available"] is False
    assert stale_cit.json()["unavailable_reason"] is not None


def test_qa_empty_kb_refuses_fabrication_and_404(client, kb_id):
    # 空知识库不编造答案，不生成引用
    resp = client.post(
        "/api/v1/runs",
        json={"query": "不存在的主题", "knowledge_base_ids": [kb_id]},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["citations"] == []
    assert "没有检索到" in data["answer"]

    # 不存在的知识库返回 404
    bad_kb = client.post(
        "/api/v1/runs",
        json={"query": "hello", "knowledge_base_ids": [99999]},
    )
    assert bad_kb.status_code == 404


def test_context_budget_and_citation_index_guard():
    hits = [
        RetrievalHit(
            chunk_id=i,
            document_id=1,
            document_version_id=1,
            knowledge_base_id=1,
            content="A" * 200,
            title_path=["章节"],
            source_location={},
            retrieval_method="hybrid",
            retrieval_score=1.0,
        )
        for i in range(1, 5)
    ]
    built = build_knowledge_context(hits, token_budget=150)
    assert len(built.items) == 1
    assert built.dropped_count == 3

    # 越界编号 [99] 与重复编号必须被过滤
    assert extract_used_indices("结论一 [1]，越界 [99]，重复 [1]。", max_index=2) == [1]


def test_openai_client_requires_api_key():
    try:
        OpenAICompatibleLLMClient(
            base_url="https://api.openai.com/v1",
            api_key="",
            model="gpt-4o-mini",
        )
        assert False, "expected LLMError"
    except LLMError:
        pass


def test_local_llm_does_not_leak_prompt_instruction() -> None:
    from backend.core.llm import LocalExtractiveLLMClient

    client = LocalExtractiveLLMClient()
    res = client.chat(
        [
            {
                "role": "user",
                "content": (
                    "用户问题：中间件有什么作用？\n\n"
                    "知识证据：\n[1] 中间件.txt\n中间件用于在工具调用前后拦截与审批。\n\n"
                    "请仅依据上述知识证据回答，并在句末标注对应编号（如 [1]）。"
                ),
            }
        ]
    )
    assert "请仅依据上述知识证据" not in res.content
    assert "[1]" in res.content


def test_research_mode_plans_subtasks_and_generates_report(client, kb_id) -> None:
    _seed_and_index(client, kb_id)

    res = client.post(
        "/api/v1/runs",
        json={
            "query": "比较 状态持久化 和 工具调用 的机制",
            "knowledge_base_ids": [kb_id],
            "mode": "research",
            "max_steps": 4,
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["mode"] == "research"
    assert body["status"] == "completed"
    assert body["steps_used"] <= 4
    assert "## 研究目标" in body["answer"]
    assert "## 核心结论" in body["answer"]
    assert len(body["citations"]) >= 1

    ev_res = client.get(f"/api/v1/runs/{body['id']}/events")
    assert ev_res.status_code == 200
    assert "research.planned" in ev_res.text
    assert "research.subtask.completed" in ev_res.text
