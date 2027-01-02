"""知识库 CRUD 接口测试（M-01）。"""


def test_create_and_get(client):
    resp = client.post(
        "/api/v1/knowledge-bases",
        json={"name": "Agent 开发知识库", "description": "RAG 与 Agent 资料"},
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == "Agent 开发知识库"
    assert body["index_status"] == "not_indexed"
    assert body["is_archived"] is False

    detail = client.get(f"/api/v1/knowledge-bases/{body['id']}")
    assert detail.status_code == 200
    assert detail.json()["id"] == body["id"]


def test_create_validation_error(client):
    resp = client.post("/api/v1/knowledge-bases", json={"name": ""})
    assert resp.status_code == 422


def test_list_and_search(client):
    client.post("/api/v1/knowledge-bases", json={"name": "Python 技术库"})
    client.post("/api/v1/knowledge-bases", json={"name": "摄影知识库"})

    resp = client.get("/api/v1/knowledge-bases")
    assert resp.status_code == 200
    assert len(resp.json()) == 2

    hit = client.get("/api/v1/knowledge-bases", params={"keyword": "摄影"})
    assert [kb["name"] for kb in hit.json()] == ["摄影知识库"]


def test_update(client):
    kb = client.post("/api/v1/knowledge-bases", json={"name": "旧名"}).json()
    resp = client.patch(
        f"/api/v1/knowledge-bases/{kb['id']}", json={"name": "新名", "is_archived": True}
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "新名"
    assert resp.json()["is_archived"] is True

    # 归档库默认不出现在列表
    assert client.get("/api/v1/knowledge-bases").json() == []
    assert len(client.get("/api/v1/knowledge-bases?include_archived=true").json()) == 1


def test_delete(client):
    kb = client.post("/api/v1/knowledge-bases", json={"name": "待删"}).json()
    resp = client.delete(f"/api/v1/knowledge-bases/{kb['id']}")
    assert resp.status_code == 204
    assert client.get(f"/api/v1/knowledge-bases/{kb['id']}").status_code == 404


def test_stats(client):
    kb = client.post("/api/v1/knowledge-bases", json={"name": "统计库"}).json()
    resp = client.get(f"/api/v1/knowledge-bases/{kb['id']}/stats")
    assert resp.status_code == 200
    assert resp.json() == {
        "document_count": 0,
        "chunk_count": 0,
        "last_document_at": None,
    }


def test_not_found(client):
    assert client.get("/api/v1/knowledge-bases/999").status_code == 404
    assert client.patch(
        "/api/v1/knowledge-bases/999", json={"name": "x"}
    ).status_code == 404
    assert client.delete("/api/v1/knowledge-bases/999").status_code == 404


def test_delete_kb_cascades_chunks_and_allows_recreate_import(client, tmp_path):
    """删除含文档和分块的知识库后，不残留孤儿 chunks，重建知识库再次导入不撞唯一约束。"""
    kb1 = client.post("/api/v1/knowledge-bases", json={"name": "诗歌"}).json()
    md = tmp_path / "caiwei.md"
    md.write_text("# 采薇\n\n昔我往矣，杨柳依依。", encoding="utf-8")

    job1 = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": kb1["id"], "files": [{"path": str(md)}]},
    ).json()
    assert client.get(f"/api/v1/ingestion-jobs/{job1['job_id']}").json()["status"] == "completed"

    assert client.delete(f"/api/v1/knowledge-bases/{kb1['id']}").status_code == 204

    kb2 = client.post("/api/v1/knowledge-bases", json={"name": "诗歌"}).json()
    assert kb2["document_count"] == 0
    assert kb2["chunk_count"] == 0

    job2 = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": kb2["id"], "files": [{"path": str(md)}]},
    ).json()
    res2 = client.get(f"/api/v1/ingestion-jobs/{job2['job_id']}").json()
    assert res2["status"] == "completed"
    assert res2["items"][0]["status"] == "completed"
