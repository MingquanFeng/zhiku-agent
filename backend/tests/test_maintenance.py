"""阶段五知识整理与维护测试（M-11 / M-14）。"""


def test_health_check_versions_refresh_and_summarize(client, kb_id, tmp_path) -> None:
    f1 = tmp_path / "guide.md"
    f1.write_text("# 初始章节\nLangChain 中间件支持拦截工具。", encoding="utf-8")
    f2 = tmp_path / "other.md"
    f2.write_text("# 关联章节\nLangChain 检索与工具审批机制。", encoding="utf-8")

    imp = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "files": [
                {"path": str(f1), "mode": "reference"},
                {"path": str(f2), "mode": "reference"},
            ],
        },
    )
    assert imp.status_code == 201
    assert client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex").status_code == 202

    docs = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}").json()
    doc1 = next(d for d in docs if d["file_name"] == "guide.md")

    # 1. 健康检查全绿
    hc = client.get(f"/api/v1/knowledge-bases/{kb_id}/health-check")
    assert hc.status_code == 200
    assert hc.json()["healthy"] is True

    # 2. 文件未变更时增量刷新跳过
    ref_same = client.post(f"/api/v1/documents/{doc1['id']}/refresh").json()
    assert ref_same["changed"] is False
    assert ref_same["reason"] == "unchanged"

    # 3. 文件修改后增量刷新生成版本 2，并将索引标为 stale
    f1.write_text("# 初始章节\n更新后的中间件与检查点说明。", encoding="utf-8")
    ref_changed = client.post(f"/api/v1/documents/{doc1['id']}/refresh").json()
    assert ref_changed["changed"] is True
    assert ref_changed["version"] == 2

    versions = client.get(f"/api/v1/documents/{doc1['id']}/versions").json()
    assert len(versions) == 2
    assert versions[0]["version"] == 2
    assert versions[0]["is_current"] is True

    # 4. 关联文档发现与自动摘要沉淀
    related = client.get(f"/api/v1/documents/{doc1['id']}/related").json()
    assert len(related) >= 1

    summ = client.post(f"/api/v1/documents/{doc1['id']}/summarize")
    assert summ.status_code == 201
    assert summ.json()["origin_type"] == "agent_summary"

    # 5. 删除源文件后健康检查应发现 missing_source_file（但不删除数据库记录）
    f1.unlink()
    hc_after = client.get(f"/api/v1/knowledge-bases/{kb_id}/health-check").json()
    assert hc_after["healthy"] is False
    assert len(hc_after["missing_files"]) == 1
