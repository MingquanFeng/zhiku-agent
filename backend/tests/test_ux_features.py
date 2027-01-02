"""Spec 0018 新增能力后端测试：文档搜索与单篇删除、导入取消、历史会话、多库问答与 SSE 流式输出。"""

import json
from pathlib import Path


def test_document_search_and_single_delete_preserves_original_file(client, kb_id, tmp_path):
    src_file = tmp_path / "唐诗赏析.md"
    src_file.write_text("# 唐诗赏析\n\n床前明月光，疑是地上霜。\n", encoding="utf-8")

    resp = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "files": [{"path": str(src_file), "mode": "reference"}],
            "texts": [{"title": "宋词摘录", "content": "明月几时有，把酒问青天。"}],
        },
    )
    assert resp.status_code == 201

    all_docs = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}").json()
    assert len(all_docs) == 2

    # 关键词过滤
    filtered = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}&q=唐诗").json()
    assert len(filtered) == 1
    assert "唐诗" in filtered[0]["title"]
    target_doc_id = filtered[0]["id"]

    # 删除单篇文档，原文件不得被删除，知识库统计同步更新
    del_resp = client.delete(f"/api/v1/documents/{target_doc_id}")
    assert del_resp.status_code == 204
    assert src_file.exists(), "单篇删除严禁删除用户电脑上的原始文件"

    after_docs = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}").json()
    assert len(after_docs) == 1
    kb = client.get(f"/api/v1/knowledge-bases/{kb_id}").json()
    assert kb["document_count"] == 1


def test_cancel_ingestion_job(client, kb_id):
    resp = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [{"title": "测试文档", "content": "一段测试内容"}],
        },
    )
    assert resp.status_code == 201
    job_id = resp.json()["job_id"]

    cancel_resp = client.post(f"/api/v1/ingestion-jobs/{job_id}/cancel")
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["id"] == job_id


def test_sessions_lifecycle_and_stream_qa_across_multiple_kbs(client, kb_id):
    kb2 = client.post("/api/v1/knowledge-bases", json={"name": "第二知识库"}).json()["id"]

    client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [{"title": "检索架构", "content": "知库支持 FTS5 与向量混合检索。"}],
        },
    )
    client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb2,
            "texts": [{"title": "桌面规范", "content": "知库桌面端采用 Tauri 2 与 Vue 3。"}],
        },
    )
    client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")
    client.post(f"/api/v1/knowledge-bases/{kb2}/reindex")

    # SSE 流式多库联合问答
    stream_resp = client.post(
        "/api/v1/runs/stream",
        json={
            "query": "知库的检索架构和桌面端技术栈是什么？",
            "knowledge_base_ids": [kb_id, kb2],
            "mode": "qa",
        },
    )
    assert stream_resp.status_code == 200
    assert "text/event-stream" in stream_resp.headers["content-type"]

    events: list[tuple[str, dict]] = []
    cur_event = ""
    for line in stream_resp.text.splitlines():
        if line.startswith("event: "):
            cur_event = line[7:].strip()
        elif line.startswith("data: "):
            events.append((cur_event, json.loads(line[6:])))

    event_names = [name for name, _ in events]
    assert "stage" in event_names
    assert "token" in event_names
    assert "done" in event_names

    done_payload = next(data for name, data in events if name == "done")
    session_id = done_payload["session_id"]
    assert set(done_payload["knowledge_base_ids"]) == {kb_id, kb2}

    # 历史会话列表（含按知识库过滤）& 详情恢复 & 删除
    sessions = client.get("/api/v1/sessions").json()
    assert len(sessions) >= 1
    assert sessions[0]["id"] == session_id
    assert sessions[0]["turn_count"] == 1

    kb_sessions = client.get(f"/api/v1/sessions?knowledge_base_id={kb_id}").json()
    assert any(s["id"] == session_id for s in kb_sessions)
    other_kb = client.post("/api/v1/knowledge-bases", json={"name": "空知识库"}).json()["id"]
    assert client.get(f"/api/v1/sessions?knowledge_base_id={other_kb}").json() == []

    detail = client.get(f"/api/v1/sessions/{session_id}").json()
    assert detail["id"] == session_id
    assert len(detail["runs"]) == 1

    del_resp = client.delete(f"/api/v1/sessions/{session_id}")
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/sessions/{session_id}").status_code == 404


def test_overview_query_samples_representative_chunks(client, kb_id):
    client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [
                {"title": "李白-静夜思", "content": "床前明月光，疑是地上霜。举头望明月，低头思故乡。"},
                {"title": "苏轼-水调歌头", "content": "明月几时有，把酒问青天。不知天上宫阙，今夕是何年。"},
                {"title": "白居易-赋得古原草送别", "content": "离离原上草，一岁一枯荣。野火烧不尽，春风吹又生。"},
            ],
        },
    )
    client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")

    # 全局概览提问：即便正文不含“知识库/核心脉络”，也应采样真实分块并给出带引用的回答
    res = client.post(
        "/api/v1/runs",
        json={
            "query": "总结当前知识库的核心脉络",
            "knowledge_base_ids": [kb_id],
            "mode": "qa",
        },
    )
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "completed"
    assert len(data["citations"]) >= 1
    assert "没有检索到足以支持回答的相关资料" not in (data["answer"] or "")

    # 轨迹中记录了 overview.sampled 事件
    ev_resp = client.get(f"/api/v1/runs/{data['id']}/events")
    assert "overview.sampled" in ev_resp.text


def test_empty_length_truncated_response_not_misreported_as_missing_data(client, kb_id, monkeypatch):
    from backend.agent import runtime as agent_runtime
    from backend.core.llm import LLMClient, LLMResponse

    class TruncatedReasoningLLM(LLMClient):
        provider = "openai"

        def chat(self, messages, *, temperature=0.2, max_tokens=4096):
            assert max_tokens >= 4096
            return LLMResponse(
                content="",
                model="reasoning-mock",
                provider="openai",
                prompt_tokens=500,
                completion_tokens=max_tokens,
                finish_reason="length",
            )

    client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [{"title": "静夜思", "content": "床前明月光，疑是地上霜。"}],
        },
    )
    client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")
    monkeypatch.setattr(agent_runtime, "get_llm_client", lambda _settings=None: TruncatedReasoningLLM())

    res = client.post(
        "/api/v1/runs",
        json={
            "query": "总结当前知识库的核心脉络",
            "knowledge_base_ids": [kb_id],
            "mode": "qa",
        },
    )
    assert res.status_code == 201
    answer = res.json()["answer"] or ""
    assert "资料不足" not in answer
    assert "长度上限" in answer


def test_true_streaming_forwards_reasoning_stage_and_incremental_tokens(client, kb_id, monkeypatch):
    import io
    import urllib.request
    from backend.agent import runtime as agent_runtime
    from backend.core.llm import OpenAICompatibleLLMClient

    sse_lines = [
        b'data: {"model":"step-5","choices":[{"delta":{"reasoning_content":"\xe6\x80\x9d\xe8\x80\x83\xe4\xb8\xad"},"finish_reason":null}]}\n\n',
        b'data: {"model":"step-5","choices":[{"delta":{"content":"\xe6\x9d\x8e\xe7\x99\xbd"},"finish_reason":null}]}\n\n',
        b'data: {"model":"step-5","choices":[{"delta":{"content":"\xe9\x9d\x99\xe5\xa4\x9c\xe6\x80\x9d [1]\xe3\x80\x82"},"finish_reason":"stop"}],"usage":{"prompt_tokens":120,"completion_tokens":12}}\n\n',
        b"data: [DONE]\n\n",
    ]

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    captured_payload: dict = {}

    def fake_urlopen(req, timeout=30.0):
        captured_payload.update(json.loads(req.data.decode("utf-8")))
        return FakeResp(b"".join(sse_lines))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        agent_runtime,
        "get_llm_client",
        lambda _settings=None: OpenAICompatibleLLMClient(
            base_url="https://mock.local/v1",
            api_key="test-key",
            model="step-5",
        ),
    )

    client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [{"title": "静夜思", "content": "床前明月光，疑是地上霜。"}],
        },
    )
    client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")

    resp = client.post(
        "/api/v1/runs/stream",
        json={
            "query": "总结当前知识库的核心脉络",
            "knowledge_base_ids": [kb_id],
            "mode": "qa",
        },
    )
    assert resp.status_code == 200
    assert captured_payload.get("stream") is True

    events: list[tuple[str, dict]] = []
    cur_event = ""
    for line in resp.text.splitlines():
        if line.startswith("event: "):
            cur_event = line[7:].strip()
        elif line.startswith("data: "):
            events.append((cur_event, json.loads(line[6:])))

    stages = [d["stage"] for name, d in events if name == "stage"]
    tokens = [d["delta"] for name, d in events if name == "token"]
    dones = [d for name, d in events if name == "done"]

    assert "retrieving" in stages
    assert "thinking" in stages
    assert "streaming" in stages
    assert tokens == ["李白", "静夜思 [1]。"]
    # 严禁泄露内部思考原文
    assert all("思考中" not in t for t in tokens)
    assert len(dones) == 1
    assert dones[0]["answer"] == "李白静夜思 [1]。"
    assert len(dones[0]["citations"]) == 1
