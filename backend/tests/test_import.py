"""文档导入模块测试（M-02/M-03）。"""

from io import BytesIO

MD_CONTENT = """---
title: Front Matter 标题
---

# RAG 入门

检索增强生成的基本流程。

## 向量检索

先召回，再重排序。

```python
def search(query):
    return index.query(query)
```

## 上下文组装

最终交给模型生成。
"""


def _make_pdf(text: str) -> bytes:
    """手工构造最小合法 PDF（含一个文本对象），供解析测试使用。"""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        4: b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    }
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for n in sorted(objs):
        offsets[n] = len(out)
        out += f"{n} 0 obj\n".encode() + objs[n] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n"
    for n in range(1, 6):
        out += f"{offsets[n]:010d} 00000 n \n".encode()
    out += (
        b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n"
        + str(xref).encode()
        + b"\n%%EOF\n"
    )
    return bytes(out)


def test_import_markdown_file(client, kb_id, tmp_path):
    md = tmp_path / "rag-notes.md"
    md.write_text(MD_CONTENT, encoding="utf-8")

    resp = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": kb_id, "files": [{"path": str(md)}]},
    )
    assert resp.status_code == 201
    job = client.get(f"/api/v1/ingestion-jobs/{resp.json()['job_id']}").json()
    assert job["status"] == "completed"
    assert job["items"][0]["status"] == "completed"

    # 文档落库
    docs = client.get(
        "/api/v1/documents", params={"knowledge_base_id": kb_id}
    ).json()
    assert len(docs) == 1
    assert docs[0]["title"] == "rag-notes"
    assert docs[0]["file_type"] == "markdown"
    assert docs[0]["language"] == "zh"

    # 详情：解析完成
    detail = client.get(f"/api/v1/documents/{docs[0]['id']}").json()
    assert detail["parse_status"] == "complete"
    assert detail["parser_name"] == "markdown"

    # 目录：两级标题
    outline = client.get(f"/api/v1/documents/{docs[0]['id']}/outline").json()
    assert [(o["level"], o["text"]) for o in outline] == [
        (1, "RAG 入门"),
        (2, "向量检索"),
        (2, "上下文组装"),
    ]

    # 知识库统计联动
    stats = client.get(f"/api/v1/knowledge-bases/{kb_id}/stats").json()
    assert stats["document_count"] == 1


def test_import_text_paste(client, kb_id):
    resp = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [{"title": "会议纪要", "content": "第一段结论。\n\n第二段行动项。"}],
        },
    )
    assert resp.status_code == 201
    job = client.get(f"/api/v1/ingestion-jobs/{resp.json()['job_id']}").json()
    assert job["status"] == "completed"

    docs = client.get(
        "/api/v1/documents", params={"knowledge_base_id": kb_id}
    ).json()
    assert docs[0]["title"] == "会议纪要"


def test_import_pdf(client, kb_id, tmp_path):
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(_make_pdf("Hello PDF Knowledge"))

    resp = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": kb_id, "files": [{"path": str(pdf)}]},
    )
    assert resp.status_code == 201
    job = client.get(f"/api/v1/ingestion-jobs/{resp.json()['job_id']}").json()
    assert job["status"] == "completed"

    docs = client.get(
        "/api/v1/documents", params={"knowledge_base_id": kb_id}
    ).json()
    assert docs[0]["file_type"] == "pdf"
    detail = client.get(f"/api/v1/documents/{docs[0]['id']}").json()
    assert detail["parse_status"] == "complete"


def test_duplicate_detection(client, kb_id, tmp_path):
    md = tmp_path / "dup.md"
    md.write_text("# 重复文档\n\n内容相同。", encoding="utf-8")

    first = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": kb_id, "files": [{"path": str(md)}]},
    ).json()
    first = client.get(f"/api/v1/ingestion-jobs/{first['job_id']}").json()
    assert first["status"] == "completed"

    # 同内容、不同文件名 → 跳过并关联
    other = tmp_path / "dup-renamed.md"
    other.write_text("# 重复文档\n\n内容相同。", encoding="utf-8")
    second = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": kb_id, "files": [{"path": str(other)}]},
    ).json()
    second = client.get(f"/api/v1/ingestion-jobs/{second['job_id']}").json()
    assert second["items"][0]["status"] == "skipped"

    docs = client.get(
        "/api/v1/documents", params={"knowledge_base_id": kb_id}
    ).json()
    assert len(docs) == 1


def test_missing_file_partial_job(client, kb_id, tmp_path):
    good = tmp_path / "ok.md"
    good.write_text("# 正常", encoding="utf-8")

    resp = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "files": [{"path": str(good)}, {"path": str(tmp_path / "nope.md")}],
        },
    )
    assert resp.status_code == 201
    job = client.get(f"/api/v1/ingestion-jobs/{resp.json()['job_id']}").json()
    # 单文件失败不影响整批（PRD 5.5）
    assert job["status"] == "partial"
    statuses = {i["status"] for i in job["items"]}
    assert statuses == {"completed", "failed"}

    docs = client.get(
        "/api/v1/documents", params={"knowledge_base_id": kb_id}
    ).json()
    assert len(docs) == 1


def test_managed_mode_copies_file(client, kb_id, tmp_path):
    md = tmp_path / "source.md"
    md.write_text("# 托管模式\n\n正文。", encoding="utf-8")

    job = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "files": [{"path": str(md), "mode": "managed"}],
        },
    ).json()
    job = client.get(f"/api/v1/ingestion-jobs/{job['job_id']}").json()
    assert job["status"] == "completed"

    docs = client.get(
        "/api/v1/documents", params={"knowledge_base_id": kb_id}
    ).json()
    assert len(docs) == 1


def test_folder_recursive_import(client, kb_id, tmp_path):
    sub = tmp_path / "notes" / "sub"
    sub.mkdir(parents=True)
    (tmp_path / "notes" / "a.md").write_text("# A", encoding="utf-8")
    (sub / "b.md").write_text("# B", encoding="utf-8")
    (sub / "ignore.bin").write_bytes(b"\x00\x01")  # 不支持格式被跳过

    resp = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "files": [{"path": str(tmp_path / "notes")}],
        },
    )
    assert resp.status_code == 201
    docs = client.get(
        "/api/v1/documents", params={"knowledge_base_id": kb_id}
    ).json()
    assert {d["title"] for d in docs} == {"a", "b"}


def test_import_validation(client, kb_id):
    # 无任何来源
    resp = client.post(
        "/api/v1/documents/import", json={"knowledge_base_id": kb_id}
    )
    assert resp.status_code == 422
    # 知识库不存在
    resp = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": 999, "texts": [{"title": "t", "content": "c"}]},
    )
    assert resp.status_code == 404


def test_job_and_document_not_found(client):
    assert client.get("/api/v1/ingestion-jobs/999").status_code == 404
    assert client.get("/api/v1/documents/999").status_code == 404
    assert client.get("/api/v1/documents/999/outline").status_code == 404


def test_item_failure_rolls_back_document_and_chunks(client, kb_id, tmp_path, monkeypatch):
    """分块或后置步骤失败时，单个 item 事务回滚不残留脏 Document/Chunk。"""
    from backend.knowledge import ingestion

    md = tmp_path / "fail.md"
    md.write_text("# 标题\n\n正文内容。", encoding="utf-8")

    def boom(*args, **kwargs):
        raise RuntimeError("chunking exploded")

    monkeypatch.setattr(ingestion, "_create_chunks", boom)
    resp = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": kb_id, "files": [{"path": str(md)}]},
    )
    assert resp.status_code == 201
    job = client.get(f"/api/v1/ingestion-jobs/{resp.json()['job_id']}").json()
    assert job["status"] == "failed"
    assert "chunking exploded" in (job["items"][0]["error"] or "")

    docs = client.get("/api/v1/documents", params={"knowledge_base_id": kb_id}).json()
    assert docs == []
    stats = client.get(f"/api/v1/knowledge-bases/{kb_id}/stats").json()
    assert stats["document_count"] == 0
    assert stats["chunk_count"] == 0
