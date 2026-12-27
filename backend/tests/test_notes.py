"""知识笔记与沉淀接口测试（M-11）。"""


def test_notes_crud_and_origin_isolation(client, kb_id) -> None:
    # 1. 新建用户笔记
    create_res = client.post(
        "/api/v1/notes",
        json={
            "knowledge_base_id": kb_id,
            "title": "LangGraph 学习笔记",
            "content": "Checkpointer 用于持久化图状态。",
            "origin_type": "user_note",
            "tags": ["langgraph", "agent"],
        },
    )
    assert create_res.status_code == 201
    note = create_res.json()
    assert note["origin_type"] == "user_note"
    assert note["tags"] == ["langgraph", "agent"]

    # 2. 新建 Agent 研究沉淀笔记，验证按 origin_type 隔离过滤
    res_research = client.post(
        "/api/v1/notes",
        json={
            "knowledge_base_id": kb_id,
            "title": "工具调用对比报告",
            "content": "## 核心结论\n结构化归纳 [1]。",
            "origin_type": "agent_research",
            "source_citation_ids": [1],
        },
    )
    assert res_research.status_code == 201

    all_notes = client.get(f"/api/v1/notes?knowledge_base_id={kb_id}").json()
    assert len(all_notes) == 2

    only_research = client.get(
        f"/api/v1/notes?knowledge_base_id={kb_id}&origin_type=agent_research"
    ).json()
    assert len(only_research) == 1
    assert only_research[0]["title"] == "工具调用对比报告"

    # 3. 更新与删除
    patch_res = client.patch(
        f"/api/v1/notes/{note['id']}",
        json={"title": "LangGraph 笔记（已修订）"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["title"] == "LangGraph 笔记（已修订）"

    del_res = client.delete(f"/api/v1/notes/{note['id']}")
    assert del_res.status_code == 204
    assert client.get(f"/api/v1/notes?knowledge_base_id={kb_id}").json()[0]["origin_type"] == "agent_research"
