"""索引模块测试（M-05）。"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.core.db import Base
from backend.knowledge.embedding import EmbeddingProvider, EmbeddingResult, HashEmbedding
from backend.knowledge.indexing import (
    IndexInProgressError,
    build_index,
    create_index_job,
    get_active_index,
)
from backend.knowledge.models import Chunk, EmbeddingRecord, IndexVersion, KnowledgeBase
from backend.knowledge.stores import SqliteFtsStore, SqliteVecStore


@pytest.fixture()
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    S = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with S() as s:
        yield s, engine
    Base.metadata.drop_all(engine)


def _setup_kb(db, n_chunks: int = 3) -> KnowledgeBase:
    kb = KnowledgeBase(name="索引测试库")
    db.add(kb)
    db.flush()
    for i in range(n_chunks):
        db.add(
            Chunk(
                document_id=1,
                document_version_id=1,
                knowledge_base_id=kb.id,
                chunk_index=i,
                content=f"知识片段内容 {i}：检索增强生成。",
            )
        )
    db.commit()
    return kb


def test_hash_embedding_deterministic():
    provider = HashEmbedding(dim=64)
    a = provider.embed("知识库检索")
    b = provider.embed("知识库检索")
    c = provider.embed("完全不同的文本")
    assert a == b
    assert a != c
    assert len(a) == 64
    assert abs(sum(v * v for v in a) - 1.0) < 1e-5  # 归一化


def test_sqlite_vec_store_roundtrip(db_session):
    db, engine = db_session
    store = SqliteVecStore(engine)
    store.ensure_table("t_test", 4)
    store.upsert("t_test", 1, [1.0, 0, 0, 0])
    store.upsert("t_test", 2, [0, 1.0, 0, 0])
    assert store.count("t_test") == 2

    hits = store.search("t_test", [0.9, 0.1, 0, 0], limit=1)
    assert hits[0].vec_rowid == 1

    store.delete("t_test", [1])
    assert store.count("t_test") == 1
    store.drop_table("t_test")


def test_build_index_lifecycle(db_session):
    db, engine = db_session
    kb = _setup_kb(db, n_chunks=3)

    index = build_index(db, kb.id, store=SqliteVecStore(engine))
    assert index.status == "active"
    assert index.chunk_count == 3
    assert index.embedding_model == "hash-embedding"
    assert kb.index_status == "indexed"

    # 向量可检索
    store = SqliteVecStore(engine)
    provider = HashEmbedding()
    query = provider.embed("知识片段内容 1")
    hits = store.search(index.vector_table, query, limit=3)
    assert {h.vec_rowid for h in hits} >= {1, 2, 3}

    # embedding_records 落库且 chunk.embedding_version 更新
    records = db.query(EmbeddingRecord).filter_by(index_version_id=index.id).all()
    assert len(records) == 3
    chunk = db.get(Chunk, 1)
    assert chunk.embedding_version == f"hash-embedding@v{index.version}"

    # 全文索引同步建立并可检索
    assert index.fts_table is not None
    fts = SqliteFtsStore(engine)
    assert fts.count(index.fts_table) == 3
    assert len(fts.search(index.fts_table, "检索增强生成", limit=3)) == 3


def test_reindex_creates_new_version(db_session):
    db, engine = db_session
    kb = _setup_kb(db)
    store = SqliteVecStore(engine)

    v1 = build_index(db, kb.id, store=store)
    v2 = build_index(db, kb.id, store=store)

    assert v1.status == "retired"
    assert v2.status == "active"
    assert v2.version > v1.version
    # 旧版本向量表被清理
    assert store.count(v2.vector_table) == 3
    tables = {
        r[0]
        for r in engine.raw_connection()
        .cursor()
        .execute("SELECT name FROM sqlite_master WHERE type='table'")
        .fetchall()
    }
    assert v1.vector_table not in tables


def test_get_active_index(db_session):
    db, engine = db_session
    kb = _setup_kb(db)
    assert get_active_index(db, kb.id) is None
    build_index(db, kb.id, store=SqliteVecStore(engine))
    active = get_active_index(db, kb.id)
    assert active is not None and active.status == "active"


class _FailingProvider(EmbeddingProvider):
    name = "failing-provider"
    dim = 64

    def embed_batch(self, texts: list[str]) -> EmbeddingResult:
        raise RuntimeError("simulated embedding failure")


def test_build_index_rollback_restores_previous_active_on_failure(db_session):
    db, engine = db_session
    kb = _setup_kb(db)
    store = SqliteVecStore(engine)

    v1 = build_index(db, kb.id, store=store)
    assert v1.status == "active"

    with pytest.raises(RuntimeError, match="simulated embedding failure"):
        build_index(db, kb.id, provider=_FailingProvider(), store=store)

    db.expire_all()
    v1_refreshed = db.get(IndexVersion, v1.id)
    v2 = db.query(IndexVersion).filter_by(knowledge_base_id=kb.id, version=2).one()
    kb_refreshed = db.get(KnowledgeBase, kb.id)

    assert v2.status == "failed"
    assert "simulated embedding failure" in (v2.error or "")
    assert v1_refreshed.status == "active"
    assert kb_refreshed.index_status == "indexed"
    # 新版本向量表已清理，旧版本向量表仍完整可用
    assert store.count(v1.vector_table) == 3
    tables = {
        r[0]
        for r in engine.raw_connection()
        .cursor()
        .execute("SELECT name FROM sqlite_master WHERE type='table'")
        .fetchall()
    }
    assert v2.vector_table not in tables


def test_initial_build_failure_marks_kb_failed(db_session):
    db, engine = db_session
    kb = _setup_kb(db)
    store = SqliteVecStore(engine)

    with pytest.raises(RuntimeError, match="simulated embedding failure"):
        build_index(db, kb.id, provider=_FailingProvider(), store=store)

    db.expire_all()
    kb_refreshed = db.get(KnowledgeBase, kb.id)
    assert kb_refreshed.index_status == "failed"
    assert get_active_index(db, kb.id) is None


def test_concurrent_index_build_rejected(db_session):
    db, _ = db_session
    kb = _setup_kb(db)
    create_index_job(db, kb.id)
    with pytest.raises(IndexInProgressError):
        create_index_job(db, kb.id)


def test_reindex_api_and_stale_and_delete_cleanup(client, kb_id):
    # 1. 导入文档并触发重建索引
    r_imp1 = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [{"title": "文档一", "content": "第一篇关于向量检索的知识。"}],
        },
    )
    assert r_imp1.status_code == 201

    r_idx1 = client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")
    assert r_idx1.status_code == 202
    v1_id = r_idx1.json()["index_version_id"]

    kb = client.get(f"/api/v1/knowledge-bases/{kb_id}").json()
    assert kb["index_status"] == "indexed"

    versions = client.get(f"/api/v1/knowledge-bases/{kb_id}/index-versions").json()
    assert len(versions) == 1
    assert versions[0]["id"] == v1_id
    assert versions[0]["status"] == "active"
    assert versions[0]["chunk_count"] >= 1

    # 2. 导入新文档后，索引状态应自动变为 stale
    r_imp2 = client.post(
        "/api/v1/documents/import",
        json={
            "knowledge_base_id": kb_id,
            "texts": [{"title": "文档二", "content": "第二篇关于重排序的知识。"}],
        },
    )
    assert r_imp2.status_code == 201
    kb_after_import = client.get(f"/api/v1/knowledge-bases/{kb_id}").json()
    assert kb_after_import["index_status"] == "stale"

    # 3. 再次重建并检查版本切换
    r_idx2 = client.post(f"/api/v1/knowledge-bases/{kb_id}/reindex")
    assert r_idx2.status_code == 202
    versions2 = client.get(f"/api/v1/knowledge-bases/{kb_id}/index-versions").json()
    assert [v["status"] for v in versions2] == ["active", "retired"]

    # 4. 缺失知识库返回 404，删除知识库应成功清理
    assert client.post("/api/v1/knowledge-bases/9999/reindex").status_code == 404
    assert client.delete(f"/api/v1/knowledge-bases/{kb_id}").status_code == 204
