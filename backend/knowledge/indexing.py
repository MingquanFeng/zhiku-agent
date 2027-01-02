"""索引管理服务（M-05，PRD 8.4/8.6）。

重建流程：
    building（新版本）→ 批量 embedding + 向量与全文写入 + embedding_records
    → active（先提交新版本与 retired 状态切换，再清理旧向量/全文表）
失败时新版本标记 failed 并清理，恢复旧 active 版本。
"""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.knowledge.embedding import (
    EmbeddingProvider,
    get_provider,
    resolve_embedding_provider,
)
from backend.knowledge.models import (
    Chunk,
    Document,
    EmbeddingRecord,
    IndexVersion,
    KnowledgeBase,
)
from backend.knowledge.stores import (
    FullTextIndex,
    SqliteFtsStore,
    SqliteVecStore,
    VectorStore,
)

BATCH_SIZE = 128

SessionFactory = Callable[[], Session]


class IndexInProgressError(RuntimeError):
    """同一知识库已有正在构建中的索引任务。"""


def _engine_of(db: Session) -> Engine:
    bind = db.get_bind()
    engine = bind.engine if hasattr(bind, "engine") else bind
    assert isinstance(engine, Engine)
    return engine


def create_index_job(
    db: Session,
    kb_id: int,
    provider: EmbeddingProvider | None = None,
) -> IndexVersion:
    """创建待构建的索引版本，并将现有 active 版本降级为 stale。"""
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise ValueError(f"knowledge base not found: {kb_id}")
    provider = provider or resolve_embedding_provider(db, kb_id)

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
        fts_table=f"fts_v{next_version}_kb{kb_id}",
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
    fts_store: FullTextIndex,
) -> IndexVersion:
    """执行向量与全文索引写入与版本原子切换；失败时回滚并恢复旧 active。"""
    kb_id = index.knowledge_base_id
    table = index.vector_table
    fts_table = index.fts_table or f"fts_v{index.version}_kb{kb_id}"
    try:
        fts_store.ensure_table(fts_table)

        # 仅索引当前有效版本（current_version_id）且非超长父块（is_parent）的叶子片段（Spec 0020）
        all_rows = db.execute(
            select(Chunk, Document)
            .outerjoin(Document, Document.id == Chunk.document_id)
            .where(Chunk.knowledge_base_id == kb_id)
            .order_by(Chunk.id)
        ).all()
        chunks: list[Chunk] = []
        docs_by_id: dict[int, Document] = {}
        for ch, doc in all_rows:
            if doc is not None:
                docs_by_id[doc.id] = doc
                if doc.current_version_id is not None and ch.document_version_id != doc.current_version_id:
                    continue
            if bool((ch.metadata_ or {}).get("is_parent")) or bool((ch.source_offset or {}).get("is_parent")):
                continue
            chunks.append(ch)

        table_ensured = False
        if not chunks:
            store.ensure_table(table, provider.dim)
            table_ensured = True

        for start in range(0, len(chunks), BATCH_SIZE):
            batch = chunks[start : start + BATCH_SIZE]
            result = provider.embed_batch([c.content for c in batch])
            actual_dim = result.dim or provider.dim
            if not table_ensured:
                index.embedding_dim = actual_dim
                store.ensure_table(table, actual_dim)
                table_ensured = True

            vec_batch: list[tuple[int, list[float]]] = []
            fts_batch: list[tuple[int, str, str, str]] = []
            for chunk, vector in zip(batch, result.vectors, strict=True):
                vec_batch.append((chunk.id, vector))
                doc = docs_by_id.get(chunk.document_id)
                title_parts = [doc.title] if doc and doc.title else []
                if chunk.title_path:
                    title_parts.extend(str(p) for p in chunk.title_path)
                fts_batch.append(
                    (
                        chunk.id,
                        " ".join(title_parts),
                        (doc.file_name or "") if doc else "",
                        chunk.content,
                    )
                )
                db.add(
                    EmbeddingRecord(
                        chunk_id=chunk.id,
                        index_version_id=index.id,
                        embedding_model=provider.name,
                        dim=actual_dim,
                        vec_rowid=chunk.id,
                    )
                )
                chunk.embedding_version = f"{provider.name}@v{index.version}"
            if hasattr(store, "upsert_many"):
                store.upsert_many(table, vec_batch)  # type: ignore[attr-defined]
            else:
                for cid, vec in vec_batch:
                    store.upsert(table, cid, vec)
            if hasattr(fts_store, "upsert_many"):
                fts_store.upsert_many(fts_table, fts_batch)  # type: ignore[attr-defined]
            else:
                for cid, t_str, fn_str, c_str in fts_batch:
                    fts_store.upsert(fts_table, cid, title=t_str, file_name=fn_str, content=c_str)
            db.commit()

        old_versions = list(
            db.scalars(
                select(IndexVersion).where(
                    IndexVersion.knowledge_base_id == kb_id,
                    IndexVersion.status == "stale",
                    IndexVersion.id != index.id,
                )
            )
        )
        old_vec_tables = [v.vector_table for v in old_versions]
        old_fts_tables = [v.fts_table for v in old_versions if v.fts_table]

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

        for old_table in old_vec_tables:
            store.drop_table(old_table)
        for old_fts in old_fts_tables:
            fts_store.drop_table(old_fts)

        db.refresh(index)
        return index
    except Exception as exc:
        db.rollback()
        for cleanup_fn, tbl in (
            (store.drop_table, table),
            (fts_store.drop_table, fts_table),
        ):
            try:
                cleanup_fn(tbl)
            except Exception:  # noqa: BLE001
                pass

        db.execute(
            update(IndexVersion)
            .where(IndexVersion.id == index.id)
            .values(status="failed", error=str(exc)[:2000])
        )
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
    fts_store: FullTextIndex | None = None,
) -> None:
    """后台执行索引构建任务（由 FastAPI BackgroundTasks 调度）。"""
    with factory() as db:
        index = db.get(IndexVersion, index_id)
        if index is None or index.status != "building":
            return
        resolved_provider = provider or get_provider(index.embedding_model, db)
        engine = _engine_of(db)
        try:
            _execute_index_job(
                db,
                index,
                resolved_provider,
                store or SqliteVecStore(engine),
                fts_store or SqliteFtsStore(engine),
            )
        except Exception:  # noqa: BLE001
            return


def build_index(
    db: Session,
    kb_id: int,
    provider: EmbeddingProvider | None = None,
    store: VectorStore | None = None,
    fts_store: FullTextIndex | None = None,
) -> IndexVersion:
    """为知识库同步构建新索引版本。"""
    resolved_provider = provider or resolve_embedding_provider(db, kb_id)
    index = create_index_job(db, kb_id, provider=resolved_provider)
    engine = _engine_of(db)
    return _execute_index_job(
        db,
        index,
        resolved_provider,
        store or SqliteVecStore(engine),
        fts_store or SqliteFtsStore(engine),
    )


def get_active_index(db: Session, kb_id: int) -> IndexVersion | None:
    return db.scalar(
        select(IndexVersion).where(
            IndexVersion.knowledge_base_id == kb_id,
            IndexVersion.status == "active",
        )
    )


def cleanup_kb_indexes(
    db: Session,
    kb_id: int,
    store: VectorStore | None = None,
    fts_store: FullTextIndex | None = None,
) -> None:
    """清理知识库关联的向量虚表、全文虚表与索引版本记录（删除知识库时调用）。"""
    engine = _engine_of(db)
    store = store or SqliteVecStore(engine)
    fts_store = fts_store or SqliteFtsStore(engine)
    versions = list(
        db.scalars(
            select(IndexVersion).where(IndexVersion.knowledge_base_id == kb_id)
        )
    )
    for ver in versions:
        store.drop_table(ver.vector_table)
        if ver.fts_table:
            fts_store.drop_table(ver.fts_table)
        db.delete(ver)
