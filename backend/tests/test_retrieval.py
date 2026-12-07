"""知识检索与重排序测试（M-06）。"""

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.core.db import Base
from backend.knowledge.models import RetrievalRecord
from backend.knowledge.reranking import RerankCandidate, Reranker, rerank_with_fallback
from backend.knowledge.retrieval import (
    HybridRetriever,
    RetrievalFilters,
    RetrievalQuery,
)
from backend.knowledge.stores import SqliteFtsStore


def test_fts_store_cjk_and_code_symbols():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    fts = SqliteFtsStore(engine)
    fts.ensure_table("fts_test")

    fts.upsert(
        "fts_test",
        1,
        title="Agent 核心设计",
        file_name="agent_core.py",
        content="使用 create_agent 构建智能体，并支持短期记忆管理。",
    )
    fts.upsert(
        "fts_test",
        2,
        title="向量存储",
        file_name="vec.md",
        content="使用 sqlite-vec 执行本地向量检索。",
    )

    # 精确代码符号
    code_hits = fts.search("fts_test", "create_agent", limit=5)
    assert [h.chunk_id for h in code_hits] == [1]

    # 两字中文词
    zh_2char = fts.search("fts_test", "记忆", limit=5)
    assert [h.chunk_id for h in zh_2char] == [1]

    # 文件名匹配
    file_hits = fts.search("fts_test", "agent_core", limit=5)
    assert [h.chunk_id for h in file_hits] == [1]

    # 含 FTS 操作符与特殊标点的安全查询不报错
    safe_hits = fts.search("fts_test", 'OR "记忆" (test) AND', limit=5)
    assert any(h.chunk_id == 1 for h in safe_hits)

    fts.delete("fts_test", [1])
    assert fts.count("fts_test") == 1


class _BrokenReranker(Reranker):
    name = "broken-reranker"

    def rerank(self, query: str, candidates: list[RerankCandidate], top_k: int):
        raise RuntimeError("rerank service timeout")


def test_rerank_degradation_preserves_retrieval_order():
    candidates = [
        RerankCandidate(chunk_id=10, content="a", retrieval_score=0.9),
        RerankCandidate(chunk_id=20, content="b", retrieval_score=0.5),
    ]
    outcome = rerank_with_fallback(
        "query", candidates, top_k=2, enabled=True, reranker=_BrokenReranker()
    )
    assert outcome.reranked is False
    assert outcome.degraded is True
    assert "timeout" in (outcome.degrade_reason or "")
    assert outcome.ordered_ids == [10, 20]
    assert outcome.scores == {}


def _seed_kb_with_docs(client, tmp_path, name: str, files: list[tuple[str, str]]) -> int:
    kb = client.post("/api/v1/knowledge-bases", json={"name": name}).json()
    kb_id = kb["id"]
    file_specs = []
    for fname, body in files:
        p = tmp_path / f"{kb_id}_{fname}"
        p.write_text(body, encoding="utf-8")
        file_specs.append({"path": str(p)})
    imp = client.post(
        "/api/v1/documents/import",
        json={"knowledge_base_id": kb_id, "files": file_specs},
    )
    assert imp.status_code == 201
    idx = client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")
    assert idx.status_code == 202
    return kb_id


def test_retrieval_search_methods_and_filters(client, tmp_path):
    kb1 = _seed_kb_with_docs(
        client,
        tmp_path,
        "主知识库",
        [
            (
                "middleware.md",
                "# LangChain 中间件\n\n中间件用于在 Agent 调用前后拦截工具执行与上下文注入。\n\n"
                "## 典型函数\n\n使用 `wrap_tool_call` 实现权限拦截。",
            ),
            (
                "notes.txt",
                "日常待办事项：周五整理摄影器材清单。",
            ),
        ],
    )
    kb2 = _seed_kb_with_docs(
        client,
        tmp_path,
        "隔离知识库",
        [("secret.md", "# 隔离内容\n\n这份中间件资料属于另一个知识库。")],
    )

    # 1. 混合检索（默认含重排序）
    r_hybrid = client.post(
        "/api/v1/retrieval/search",
        json={
            "query": "LangChain 中间件 wrap_tool_call 拦截",
            "knowledge_base_ids": [kb1],
            "method": "hybrid",
            "top_k": 5,
        },
    )
    assert r_hybrid.status_code == 200
    body = r_hybrid.json()
    assert body["total"] >= 1
    assert body["reranked"] is True
    assert body["rerank_degraded"] is False
    assert body["retrieval_record_id"] is not None
    top_hit = body["hits"][0]
    assert top_hit["knowledge_base_id"] == kb1
    assert top_hit["rerank_score"] is not None
    assert top_hit["source_location"]["file_type"] == "markdown"
    assert "middleware.md" in top_hit["source_location"]["file_name"]
    # 作用域严格隔离：不得出现 kb2
    assert all(h["knowledge_base_id"] == kb1 for h in body["hits"])

    # 2. 关键词检索精确命中代码标识符
    r_kw = client.post(
        "/api/v1/retrieval/search",
        json={
            "query": "wrap_tool_call",
            "knowledge_base_ids": [kb1],
            "method": "keyword",
            "rerank": False,
        },
    )
    assert r_kw.status_code == 200
    assert r_kw.json()["reranked"] is False
    assert any("wrap_tool_call" in h["content"] for h in r_kw.json()["hits"])

    # 3. 向量检索
    r_vec = client.post(
        "/api/v1/retrieval/search",
        json={
            "query": "Agent 工具执行拦截",
            "knowledge_base_ids": [kb1],
            "method": "vector",
        },
    )
    assert r_vec.status_code == 200
    assert r_vec.json()["total"] >= 1

    # 4. 元数据过滤（仅 txt）
    r_filtered = client.post(
        "/api/v1/retrieval/search",
        json={
            "query": "摄影 器材 中间件",
            "knowledge_base_ids": [kb1],
            "method": "hybrid",
            "filters": {"file_types": ["txt"]},
        },
    )
    assert r_filtered.status_code == 200
    assert r_filtered.json()["total"] == 1
    assert r_filtered.json()["hits"][0]["source_location"]["file_type"] == "txt"

    # 5. 多知识库联合检索
    r_multi = client.post(
        "/api/v1/retrieval/search",
        json={
            "query": "中间件",
            "knowledge_base_ids": [kb1, kb2],
            "method": "keyword",
        },
    )
    assert r_multi.status_code == 200
    kbs_hit = {h["knowledge_base_id"] for h in r_multi.json()["hits"]}
    assert kbs_hit == {kb1, kb2}


def test_retrieval_debug_and_validation(client, tmp_path):
    kb_id = _seed_kb_with_docs(
        client,
        tmp_path,
        "调试库",
        [("rag.md", "# 混合检索\n\n通过 RRF 融合全文检索与向量检索。")],
    )

    resp = client.post(
        "/api/v1/retrieval/debug",
        json={"query": "RRF 混合检索", "knowledge_base_ids": [kb_id]},
    )
    assert resp.status_code == 200
    dbg = resp.json()
    assert "RRF" in dbg["query_terms"]
    assert len(dbg["active_indexes"]) == 1
    assert len(dbg["keyword_hits"]) >= 1
    assert len(dbg["vector_hits"]) >= 1
    assert len(dbg["fused_hits"]) >= 1
    assert len(dbg["final_hits"]) >= 1

    # 未建立索引的新知识库应安全返回空结果
    empty_kb = client.post("/api/v1/knowledge-bases", json={"name": "空库"}).json()
    r_empty = client.post(
        "/api/v1/retrieval/search",
        json={"query": "任意问题", "knowledge_base_ids": [empty_kb["id"]]},
    )
    assert r_empty.status_code == 200
    assert r_empty.json()["total"] == 0

    # 不存在的知识库返回 404；空请求参数返回 422
    assert (
        client.post(
            "/api/v1/retrieval/search",
            json={"query": "test", "knowledge_base_ids": [99999]},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/retrieval/search",
            json={"query": "", "knowledge_base_ids": [kb_id]},
        ).status_code
        == 422
    )


def test_hybrid_retriever_records_rerank_degradation(client, tmp_path):
    """验证 HybridRetriever 在重排序模型故障时降级并持久化记录（PRD 10.4）。"""
    from backend.api.app import app
    from backend.core.db import get_db

    kb_id = _seed_kb_with_docs(
        client,
        tmp_path,
        "降级测试库",
        [("doc.md", "# 标题\n\n向量检索与关键词检索结合。")],
    )

    db_gen = app.dependency_overrides[get_db]()
    db = next(db_gen)
    try:
        retriever = HybridRetriever(db, reranker=_BrokenReranker())
        res = retriever.search(
            RetrievalQuery(query="向量检索", knowledge_base_ids=[kb_id], top_k=5)
        )
        assert len(res.hits) >= 1
        assert res.reranked is False
        assert res.rerank_degraded is True
        assert "timeout" in (res.degrade_reason or "")
        assert all(h.rerank_score is None for h in res.hits)

        rec = db.scalar(
            select(RetrievalRecord).where(RetrievalRecord.id == res.retrieval_record_id)
        )
        assert rec is not None
        assert rec.reranked is False
        assert rec.rerank_degraded is True
    finally:
        db_gen.close()
