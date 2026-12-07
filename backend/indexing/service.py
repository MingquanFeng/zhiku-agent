"""索引管理服务（M-05，PRD 8.4/8.6）。

重建流程：
    building（新版本）→ 批量 embedding + 向量写入 + embedding_records
    → active（先提交新版本与 retired 状态切换，再清理旧向量表）
失败时新版本标记 failed 并清理，恢复旧 active 版本，旧索引不受影响
（PRD 8.6：不完整新版本不投入检索）。
"""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.chunking.models import Chunk
from backend.embedding import DEFAULT_PROVIDER, EmbeddingProvider
from backend.indexing.base import VectorStore
from backend.indexing.models import EmbeddingRecord, IndexVersion
from backend.indexing.sqlite_vec_store import SqliteVecStore
from backend.knowledge.models import KnowledgeBase

BATCH_SIZE = 128  # PRD 8.2 批量向量生成

SessionFactory = Callable[[], Session]


class IndexInProgressError(RuntimeError):
    """同一知识库已有正在构建中的索引任务。"""


def _default_store(db: Session) -> SqliteVecStore:
    bind = db.get_bind()
    engine = bind.engine if hasattr(bind, "engine") else bind
    assert isinstance(engine, Engine)
    return SqliteVecStore(engine)


def create_index_job(
    db: Session,
    kb_id: int,
    provider: EmbeddingProvider | None = None,
) -> IndexVersion:
    """创建待构建的索引版本，并将现有 active 版本降级为 stale。"""
    provider = provider or DEFAULT_PROVIDER

    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise ValueError(f"knowledge base not found: {kb_id}")

    building = db.scalar(
        select(IndexVersion).where(
            IndexVersion.knowledge_base_id == kb_id,
            IndexVersion.status == "building",
        )
    )
    if building is not None:
        raise IndexInProgressError(f"index build already in progress for kb {kb_id}")

    kb.index_status = "indexing"

    next_version = (
        db.scalar(
            select(func.max(IndexVersion.version)).where(
                IndexVersion.knowledge_base_id == kb_id
            )
        )
        or 0
    ) + 1

    # 旧 active 降级为 stale，待新版本成功后原子切换为 retired
    db.execute(
        update(IndexVersion)
        .where(
            IndexVersion.knowledge_base_id == kb_id,
            IndexVersion.status == "active",
        )
        .values(status="stale")
    )

    index = IndexVersion(
        knowledge_base_id=kb_id,
        version=next_version,
        embedding_model=provider.name,
        embedding_dim=provider.dim,
        vector_table=f"idx_v{next_version}_kb{kb_id}",
        status="building",
    )
    db.add(index)
    db.commit()
    db.refresh(index)
    return index


def _execute_index_job(
    db: Session,
    index: IndexVersion,
    provider: EmbeddingProvider,
    store: VectorStore,
) -> IndexVersion:
    """执行向量生成、写入与版本原子切换；失败时回滚并恢复旧 active。"""
    kb_id = index.knowledge_base_id
    table = index.vector_table
    try:
        store.ensure_table(table, provider.dim)

        chunks = list(
            db.scalars(
                select(Chunk)
                .where(Chunk.knowledge_base_id == kb_id)
                .order_by(Chunk.id)
            )
        )
        # vec_rowid 直接使用 chunk.id，稳定且便于映射
        for start in range(0, len(chunks), BATCH_SIZE):
            batch = chunks[start : start + BATCH_SIZE]
            result = provider.embed_batch([c.content for c in batch])
            for chunk, vector in zip(batch, result.vectors, strict=True):
                store.upsert(table, chunk.id, vector)
                db.add(
                    EmbeddingRecord(
                        chunk_id=chunk.id,
                        index_version_id=index.id,
                        embedding_model=provider.name,
                        dim=provider.dim,
                        vec_rowid=chunk.id,
                    )
                )
                chunk.embedding_version = f"{provider.name}@v{index.version}"
            db.commit()

        # 先原子提交状态切换，再清理旧向量表，避免提交失败导致旧表已删
        old_tables = list(
            db.scalars(
                select(IndexVersion.vector_table).where(
                    IndexVersion.knowledge_base_id == kb_id,
                    IndexVersion.status == "stale",
                    IndexVersion.id != index.id,
                )
            )
        )

        index.chunk_count = len(chunks)
        index.status = "active"
        index.activated_at = datetime.now(UTC)

        db.execute(
            update(IndexVersion)
            .where(
                IndexVersion.knowledge_base_id == kb_id,
                IndexVersion.status == "stale",
            )
            .values(status="retired")
        )

        kb = db.get(KnowledgeBase, kb_id)
        if kb is not None:
            kb.index_status = "indexed"
        db.commit()

        for old_table in old_tables:
            store.drop_table(old_table)

        db.refresh(index)
        return index
    except Exception as exc:
        db.rollback()
        try:
            store.drop_table(table)
        except Exception:  # noqa: BLE001 清理失败不得掩盖原始异常
            pass

        db.execute(
            update(IndexVersion)
            .where(IndexVersion.id == index.id)
            .values(status="failed", error=str(exc)[:2000])
        )
        # 仅恢复本次降级为 stale 的旧版本，不触碰已清理向量表的 retired 版本
        db.execute(
            update(IndexVersion)
            .where(
                IndexVersion.knowledge_base_id == kb_id,
                IndexVersion.status == "stale",
            )
            .values(status="active")
        )
        kb = db.get(KnowledgeBase, kb_id)
        if kb is not None:
            active = get_active_index(db, kb_id)
            kb.index_status = "indexed" if active else "failed"
        db.commit()
        raise


def run_index_job(
    index_id: int,
    factory: SessionFactory,
    provider: EmbeddingProvider | None = None,
    store: VectorStore | None = None,
) -> None:
    """后台执行索引构建任务（由 FastAPI BackgroundTasks 调度）。"""
    provider = provider or DEFAULT_PROVIDER
    with factory() as db:
        index = db.get(IndexVersion, index_id)
        if index is None or index.status != "building":
            return
        try:
            _execute_index_job(db, index, provider, store or _default_store(db))
        except Exception:  # noqa: BLE001 错误信息已写入 IndexVersion.error
            return


def build_index(
    db: Session,
    kb_id: int,
    provider: EmbeddingProvider | None = None,
    store: VectorStore | None = None,
) -> IndexVersion:
    """为知识库同步构建新索引版本。"""
    provider = provider or DEFAULT_PROVIDER
    index = create_index_job(db, kb_id, provider=provider)
    return _execute_index_job(db, index, provider, store or _default_store(db))


def get_active_index(db: Session, kb_id: int) -> IndexVersion | None:
    return db.scalar(
        select(IndexVersion).where(
            IndexVersion.knowledge_base_id == kb_id,
            IndexVersion.status == "active",
        )
    )


def cleanup_kb_indexes(
    db: Session, kb_id: int, store: VectorStore | None = None
) -> None:
    """清理知识库关联的向量虚表与索引版本记录（删除知识库时调用）。"""
    store = store or _default_store(db)
    versions = list(
        db.scalars(
            select(IndexVersion).where(IndexVersion.knowledge_base_id == kb_id)
        )
    )
    for ver in versions:
        store.drop_table(ver.vector_table)
        db.delete(ver)
