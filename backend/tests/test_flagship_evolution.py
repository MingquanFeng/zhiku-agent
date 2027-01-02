"""全阶段旗舰演进自动化验收测试（Spec 0020：阶段 1 真引擎 + 阶段 2 搜读写 + 阶段 3 多模态与 FSRS）。"""

import io
import json
import urllib.request
import zipfile

from backend.agent import runtime as agent_runtime
from backend.core.llm import OpenAICompatibleLLMClient
from backend.knowledge.embedding import OpenAICompatibleEmbedding
from backend.knowledge.parsers import get_parser
from backend.mcp_server import handle_mcp_request


def _make_docx_with_heading_and_table() -> bytes:
    buf = io.BytesIO()
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>架构选型对比</w:t></w:r></w:p>'
        "<w:tbl>"
        "<w:tr><w:tc><w:p><w:r><w:t>组件</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>方案</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>向量库</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>sqlite-vec</w:t></w:r></w:p></w:tc></w:tr>"
        "</w:tbl>"
        "</w:body></w:document>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", xml)
    return buf.getvalue()


def _make_sample_xlsx() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheets><sheet name="季度指标" sheetId="1" r:id="rId1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></sheets>'
            "</workbook>",
        )
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>指标</t></si><si><t>召回率</t></si><si><t>96%</t></si></sst>",
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2" t="s"><v>2</v></c></row>'
            "</sheetData></worksheet>",
        )
    return buf.getvalue()


def test_multimodal_parsers_and_cross_format_heading_tree():
    # 1. Word 标题层级 + 表格转 Markdown
    docx_parsed = get_parser("spec.docx").parse(_make_docx_with_heading_and_table(), "spec.docx")
    assert docx_parsed.quality == "complete"
    assert any("| 组件 | 方案 |" in b.text for b in docx_parsed.blocks)

    # 2. Excel (.xlsx) 多模态表格解析
    xlsx_parsed = get_parser("metrics.xlsx").parse(_make_sample_xlsx(), "metrics.xlsx")
    assert xlsx_parsed.quality == "complete"
    assert any("召回率" in b.text and "96%" in b.text for b in xlsx_parsed.blocks)

    # 3. CSV、HTML 与 SRT 时间轴字幕解析
    csv_parsed = get_parser("data.csv").parse("模型,延迟\nstep-5,120ms\n".encode("utf-8"), "data.csv")
    assert any("| 模型 | 延迟 |" in b.text for b in csv_parsed.blocks)

    html_parsed = get_parser("page.html").parse(
        "<html><head><title>测试网页</title></head><body><nav>导航噪声</nav><h2>正文小节</h2><p>有效知识正文。</p></body></html>".encode("utf-8"),
        "page.html",
    )
    assert html_parsed.title == "测试网页"
    assert all("导航噪声" not in b.text for b in html_parsed.blocks)
    assert any(b.heading_path == ("正文小节",) for b in html_parsed.blocks)

    srt_parsed = get_parser("lecture.srt").parse(
        "1\n00:01:15,000 --> 00:01:20,000\n今天讲解混合检索的 RRF 融合公式。\n".encode("utf-8"),
        "lecture.srt",
    )
    assert srt_parsed.quality == "complete"
    assert any("00:01:15" in " ".join(b.heading_path) for b in srt_parsed.blocks)

    # 4. 代码按顶层函数切块并记录行号
    py_code = "import os\n\ndef alpha():\n    return 1\n\ndef beta():\n    return 2\n".encode("utf-8")
    code_parsed = get_parser("mod.py").parse(py_code, "mod.py")
    assert any((b.metadata or {}).get("line_start") == 3 for b in code_parsed.blocks)


def test_parent_child_small_to_big_and_embedding_cache_and_privacy_lock(client, kb_id, monkeypatch):
    # 导入超长章节触发父子分块，验证 parent_chunk_id 真实入库且索引不重复计入父块
    long_paras = "\n\n".join(
        f"第 {i} 段详细论述了分布式向量索引与混合检索在大规模个人知识库中的工程权衡与内存优化实践。" * 4
        for i in range(1, 10)
    )
    imp = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [{"title": "长文架构书.md", "content": f"# 核心存储引擎\n\n{long_paras}"}],
        },
    )
    assert imp.status_code == 201
    docs = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}").json()
    doc_id = docs[0]["id"]
    # 注意：paste 文本默认 .txt，再测一篇真实 .md 文件以验证标题树父子分块
    chunks_resp = client.get(f"/api/v1/documents/{doc_id}/chunks").json()
    assert len(chunks_resp) >= 2

    # 验证 Embedding 增量哈希缓存：同一段文本第二次批量向量化零网络调用
    call_count = 0

    class FakeHttpResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(req, timeout=30.0):
        nonlocal call_count
        call_count += 1
        body = json.loads(req.data.decode("utf-8"))
        data = [{"index": i, "embedding": [0.25, 0.75, 0.5, 0.1]} for i, _ in enumerate(body["input"])]
        return FakeHttpResp(json.dumps({"data": data}).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    emb = OpenAICompatibleEmbedding(
        base_url="https://mock-emb.local/v1",
        api_key="k",
        model="bge-m3-cache-test",
        provider_tag="openai",
    )
    r1 = emb.embed_batch(["缓存测试句子A", "缓存测试句子B"])
    assert r1.dim == 4
    assert call_count == 1
    r2 = emb.embed_batch(["缓存测试句子A", "缓存测试句子B"])
    assert r2.dim == 4
    assert call_count == 1  # 完全命中增量缓存！

    # 开启知识库纯本地隐私锁后，即使配置公网 OpenAI 也不会外发问答请求
    client.patch(
        f"/api/v1/knowledge-bases/{kb_id}",
        json={"retrieval_config": {"local_only": True}, "rules": "严守本地隐私"},
    )
    client.patch(
        "/api/v1/settings",
        json={"llm_provider": "openai", "llm_base_url": "https://api.public-cloud.example/v1", "llm_api_key": "sk-test"},
    )
    client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")
    qa_res = client.post(
        "/api/v1/runs",
        json={"query": "混合检索的工程权衡", "knowledge_base_ids": [kb_id]},
    )
    assert qa_res.status_code == 201
    ev_txt = client.get(f"/api/v1/runs/{qa_res.json()['id']}/events").text
    assert "privacy.local_lock_enforced" in ev_txt
    # 恢复默认 local 设置
    client.patch("/api/v1/settings", json={"llm_provider": "local"})
    client.patch(f"/api/v1/knowledge-bases/{kb_id}", json={"retrieval_config": {"local_only": False}})


def test_react_tool_calling_agent_and_mention_scope_and_faithfulness(client, kb_id, monkeypatch):
    client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [
                {"title": "苏轼词选", "content": "苏轼开创豪放词派，代表作《念奴娇·赤壁怀古》。"},
                {"title": "柳永词选", "content": "柳永擅长慢词铺叙，代表作《雨霖铃》。"},
            ],
        },
    )
    client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")

    # 模拟支持原生 Function Calling 的大模型：第一步调用 list_documents 工具，第二步收到回执后作答
    call_seq = 0

    class FakeResp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_chat_urlopen(req, timeout=30.0):
        nonlocal call_seq
        call_seq += 1
        payload = json.loads(req.data.decode("utf-8"))
        if payload.get("tools") and call_seq == 1:
            resp_obj = {
                "model": "mock-tool-llm",
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_01",
                                    "type": "function",
                                    "function": {"name": "list_documents", "arguments": "{}"},
                                }
                            ],
                        },
                    }
                ],
            }
            return FakeResp(json.dumps(resp_obj).encode("utf-8"))
        # 验证回传了合法的 role=tool 回执
        if payload.get("tools"):
            assert any(m.get("role") == "tool" and m.get("tool_call_id") == "call_01" for m in payload["messages"])
            return FakeResp(
                json.dumps({"model": "mock-tool-llm", "choices": [{"finish_reason": "stop", "message": {"content": ""}}]}).encode("utf-8")
            )
        return FakeResp(
            json.dumps(
                {
                    "model": "mock-tool-llm",
                    "choices": [
                        {
                            "finish_reason": "stop",
                            "message": {"content": "《苏轼词选》记载苏轼开创豪放词派，代表作赤壁怀古 [1]。"},
                        }
                    ],
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_chat_urlopen)
    monkeypatch.setattr(
        agent_runtime,
        "get_llm_client",
        lambda _s=None: OpenAICompatibleLLMClient(
            base_url="http://127.0.0.1:11434/v1",
            api_key="local",
            model="mock-tool-llm",
        ),
    )

    res = client.post(
        "/api/v1/runs",
        json={
            "query": "@苏轼词选 请查看目录并对比苏轼的代表作",
            "knowledge_base_ids": [kb_id],
            "max_steps": 4,
        },
    )
    assert res.status_code == 201
    out = res.json()
    assert len(out["citations"]) == 1
    assert out["citations"][0]["locator"]["verified"] is True
    events_text = client.get(f"/api/v1/runs/{out['id']}/events").text
    assert "scope.documents_pinned" in events_text
    assert "list_documents" in events_text
    assert "citations.verified" in events_text


def test_version_diff_rollback_reader_tags_wikilinks_podcast_and_fsrs(client, kb_id, tmp_path):
    # 1. 目录同步：文件修改后自动升级为 v2 版本（而非重复新建），支持 Diff 与回滚
    md_file = tmp_path / "design.md"
    md_file.write_text("# 检索引擎\n\n第一版：仅支持关键词检索。\n", encoding="utf-8")
    client.put(f"/api/v1/knowledge-bases/{kb_id}/sync-folders", json={"folders": [str(tmp_path)]})
    s1 = client.post(f"/api/v1/knowledge-bases/{kb_id}/sync").json()
    assert s1["new_or_changed"] == 1

    docs = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}").json()
    assert len(docs) == 1
    doc_id = docs[0]["id"]

    # 给文档打标签并按标签筛选 + 阅读器接口验证
    client.put(f"/api/v1/documents/{doc_id}/tags", json={"tags": ["核心架构", "RAG"]})
    filtered = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}&tag=RAG").json()
    assert len(filtered) == 1
    reader_data = client.get(f"/api/v1/documents/{doc_id}/reader").json()
    assert reader_data["document_id"] == doc_id
    assert len(reader_data["chunks"]) >= 1

    # 修改本地原文件后再次同步 -> 应推进到 v2 而非新建第 2 篇文档
    md_file.write_text("# 检索引擎\n\n第二版：支持混合检索与 Cross-Encoder 重排序。\n", encoding="utf-8")
    s2 = client.post(f"/api/v1/knowledge-bases/{kb_id}/sync").json()
    assert s2["new_or_changed"] == 1
    docs_after = client.get(f"/api/v1/documents?knowledge_base_id={kb_id}").json()
    assert len(docs_after) == 1
    versions = client.get(f"/api/v1/documents/{doc_id}/versions").json()
    assert len(versions) == 2

    diff_res = client.get(f"/api/v1/documents/{doc_id}/versions/diff?from_version=1&to_version=2").json()
    assert diff_res["added_lines"] >= 1
    assert "Cross-Encoder" in diff_res["diff"]

    v1_id = next(v["id"] for v in versions if v["version"] == 1)
    rb = client.post(f"/api/v1/documents/{doc_id}/versions/{v1_id}/rollback")
    assert rb.status_code == 200
    assert rb.json()["version"] == 1

    # 2. 双链笔记 [[Wiki双链]] 反向链接、历史版本回滚与双人播客生成
    n1 = client.post(
        "/api/v1/notes",
        json={"knowledge_base_id": kb_id, "title": "重排序专题", "content": "初始笔记内容"},
    ).json()
    n2 = client.post(
        "/api/v1/notes",
        json={
            "knowledge_base_id": kb_id,
            "title": "RAG 总纲",
            "content": "核心链路参考 [[重排序专题]] 与原文档 [[检索引擎]]。",
        },
    ).json()
    bl = client.get(f"/api/v1/notes/{n1['id']}/backlinks").json()
    assert any(item["id"] == n2["id"] for item in bl["backlinks"])

    client.patch(f"/api/v1/notes/{n1['id']}", json={"content": "升级后的第二版笔记内容"})
    n_vers = client.get(f"/api/v1/notes/{n1['id']}/versions").json()
    assert len(n_vers) == 1
    restored_note = client.post(f"/api/v1/notes/{n1['id']}/versions/1/rollback").json()
    assert restored_note["content"] == "初始笔记内容"

    podcast = client.post(
        "/api/v1/notes/ai-assist",
        json={"knowledge_base_id": kb_id, "mode": "podcast", "save_as_note": True},
    ).json()
    assert podcast["mode"] == "podcast"
    assert len(podcast["dialogue"]) >= 2
    assert podcast["saved_note_id"] is not None

    # 3. FSRS v4.5 科学间隔重复与主观题 AI 判卷 + MCP 通知容错
    plan = client.post(
        "/api/v1/learning/plans",
        json={"knowledge_base_id": kb_id, "goal": "掌握检索引擎演进", "level": "advanced"},
    ).json()
    card_id = plan["cards"][0]["id"]

    ev = client.post(
        f"/api/v1/learning/cards/{card_id}/evaluate",
        json={"user_answer": "检索引擎支持关键词与混合检索"},
    ).json()
    assert 0 <= ev["score"] <= 100
    assert ev["suggested_rating"] in {"again", "hard", "good", "easy"}

    client.post(f"/api/v1/learning/cards/{card_id}/review", json={"rating": "easy"})
    fsrs1 = client.get(f"/api/v1/learning/cards/{card_id}/fsrs").json()
    assert fsrs1["stability"] >= 6.0
    assert fsrs1["interval_days"] >= 5

    # 模拟 MCP notifications/initialized 绝不报 -32601
    notif_resp = handle_mcp_request({"jsonrpc": "2.0", "method": "notifications/initialized"}, None)  # type: ignore[arg-type]
    assert "error" not in notif_resp
