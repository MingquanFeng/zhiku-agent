"""分块 API 与管道集成测试（M-04）。"""


def test_document_chunks_after_import(client, kb_id, tmp_path):
    md = tmp_path / "chunked.md"
    md.write_text(
        "# 一级标题\n\n第一章内容。\n\n## 二级标题\n\n第二章内容。\n\n# 另一章\n\n第三章内容。",
        encoding="utf-8",
    )
    resp = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": kb_id, "files": [{"path": str(md)}]},
    )
    job = client.get(f"/api/v1/ingestion-jobs/{resp.json()['job_id']}").json()
    assert job["status"] == "completed"

    doc_id = job["items"][0]["document_id"]
    chunks = client.get(f"/api/v1/documents/{doc_id}/chunks").json()
    assert len(chunks) == 3
    assert chunks[0]["title_path"] == ["一级标题"]
    assert chunks[1]["title_path"] == ["一级标题", "二级标题"]
    assert chunks[0]["chunk_index"] == 0
    assert chunks[0]["token_count"] > 0
    assert chunks[0]["content_hash"]
    assert chunks[0]["metadata"]["strategy"] == "heading"

    # 单块详情
    detail = client.get(f"/api/v1/chunks/{chunks[1]['id']}").json()
    assert detail["content"] == "第二章内容。"

    # 知识库 chunk_count 联动
    stats = client.get(f"/api/v1/knowledge-bases/{kb_id}/stats").json()
    assert stats["chunk_count"] == 3


def test_chunks_404(client, kb_id):
    assert client.get("/api/v1/documents/999/chunks").status_code == 404
    assert client.get("/api/v1/chunks/999").status_code == 404
