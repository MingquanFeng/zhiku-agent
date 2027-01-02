"""zhiku-agent MCP Server 协议与权限隔离测试（PRD 第 34 章）。"""

import json

from backend.core.db import get_session_factory
from backend.mcp_server import handle_mcp_request
from backend.tests.test_agent_qa import _seed_and_index


def test_mcp_tools_and_kb_permission_isolation(client, kb_id) -> None:
    doc_id = _seed_and_index(client, kb_id)
    other_kb = client.post("/api/v1/knowledge-bases", json={"name": "未授权库"}).json()["id"]
    factory = client.app.dependency_overrides[get_session_factory]()
    with factory() as db_session:

        # 1. initialize & tools/list
        init_resp = handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"}, db_session)
        assert init_resp["result"]["serverInfo"]["name"] == "zhiku-agent-mcp"

        list_resp = handle_mcp_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, db_session)
        names = {t["name"] for t in list_resp["result"]["tools"]}
        assert names == {
            "list_knowledge_bases",
            "search_knowledge",
            "read_document",
            "save_note",
            "run_research",
        }

        kbs_resp = handle_mcp_request(
            {
                "jsonrpc": "2.0",
                "id": 20,
                "method": "tools/call",
                "params": {"name": "list_knowledge_bases", "arguments": {}},
            },
            db_session,
            allowed_kb_ids=[kb_id],
        )
        assert kbs_resp["result"]["isError"] is False
        kbs_data = json.loads(kbs_resp["result"]["content"][0]["text"])
        assert [k["id"] for k in kbs_data] == [kb_id]

        # 2. 授权范围内检索、读取、笔记沉淀与研究均成功
        s_resp = handle_mcp_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "search_knowledge",
                    "arguments": {"query": "Checkpointer", "knowledge_base_id": kb_id},
                },
            },
            db_session,
            allowed_kb_ids=[kb_id],
        )
        assert s_resp["result"]["isError"] is False
        hits = json.loads(s_resp["result"]["content"][0]["text"])
        assert len(hits) >= 1

        r_resp = handle_mcp_request(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "read_document", "arguments": {"document_id": doc_id}},
            },
            db_session,
            allowed_kb_ids=[kb_id],
        )
        assert r_resp["result"]["isError"] is False

        n_resp = handle_mcp_request(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "save_note",
                    "arguments": {
                        "knowledge_base_id": kb_id,
                        "title": "MCP 笔记",
                        "content": "通过 MCP 沉淀",
                    },
                },
            },
            db_session,
            allowed_kb_ids=[kb_id],
        )
        assert n_resp["result"]["isError"] is False

        # 3. 越权访问未授权知识库必须拒绝
        denied = handle_mcp_request(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "search_knowledge",
                    "arguments": {"query": "anything", "knowledge_base_id": other_kb},
                },
            },
            db_session,
            allowed_kb_ids=[kb_id],
        )
        assert denied["result"]["isError"] is True
        assert "access denied" in denied["result"]["content"][0]["text"]


def test_mcp_streamable_http_endpoint(client, kb_id) -> None:
    _seed_and_index(client, kb_id)
    init_res = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-03-26"},
        },
    )
    assert init_res.status_code == 200
    assert init_res.json()["result"]["protocolVersion"] == "2025-03-26"

    notif_res = client.post(
        "/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}
    )
    assert notif_res.status_code == 202

    list_res = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_res.status_code == 200
    assert len(list_res.json()["result"]["tools"]) == 5

    call_res = client.post(
        f"/mcp?allowed_kbs={kb_id}",
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_knowledge_bases", "arguments": {}},
        },
    )
    assert call_res.status_code == 200
    assert call_res.json()["result"]["isError"] is False
