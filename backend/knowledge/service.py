"""知识库 CRUD 服务（M-01，PRD 4.3）。"""

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from backend.knowledge.models import (
    Chunk,
    Document,
    DocumentSource,
    DocumentVersion,
    EmbeddingRecord,
    IndexVersion,
    IngestionJob,
    IngestionJobItem,
    KnowledgeBase,
)


def create_kb(db: Session, **fields) -> KnowledgeBase:
    kb = KnowledgeBase(**fields)
    db.add(kb)
    db.commit()
    db.refresh(kb)
    return kb


def get_kb(db: Session, kb_id: int) -> KnowledgeBase | None:
    return db.get(KnowledgeBase, kb_id)


def list_kbs(
    db: Session, *, include_archived: bool = False, keyword: str | None = None
) -> list[KnowledgeBase]:
    stmt = select(KnowledgeBase)
    if not include_archived:
        stmt = stmt.where(KnowledgeBase.is_archived.is_(False))
    if keyword:
        stmt = stmt.where(
            KnowledgeBase.name.ilike(f"%{keyword}%")
            | KnowledgeBase.description.ilike(f"%{keyword}%")
        )
    stmt = stmt.order_by(KnowledgeBase.updated_at.desc())
    return list(db.scalars(stmt))


def update_kb(db: Session, kb: KnowledgeBase, fields: dict) -> KnowledgeBase:
    for key, value in fields.items():
        setattr(kb, key, value)
    db.commit()
    db.refresh(kb)
    return kb


def delete_kb(db: Session, kb: KnowledgeBase) -> None:
    """删除知识库记录及其索引与关联子表数据，不动用户原始文件（PRD 4.3）。"""
    from backend.knowledge.indexing import cleanup_kb_indexes

    cleanup_kb_indexes(db, kb.id)
    doc_ids = select(Document.id).where(Document.knowledge_base_id == kb.id)
    chunk_ids = select(Chunk.id).where(Chunk.knowledge_base_id == kb.id)
    job_ids = select(IngestionJob.id).where(IngestionJob.knowledge_base_id == kb.id)

    db.execute(delete(EmbeddingRecord).where(EmbeddingRecord.chunk_id.in_(chunk_ids)))
    db.execute(delete(Chunk).where(Chunk.knowledge_base_id == kb.id))
    db.execute(delete(DocumentSource).where(DocumentSource.document_id.in_(doc_ids)))
    db.execute(delete(DocumentVersion).where(DocumentVersion.document_id.in_(doc_ids)))
    db.execute(delete(IngestionJobItem).where(IngestionJobItem.job_id.in_(job_ids)))
    db.execute(delete(IngestionJob).where(IngestionJob.knowledge_base_id == kb.id))
    db.execute(delete(IndexVersion).where(IndexVersion.knowledge_base_id == kb.id))
    db.execute(delete(Document).where(Document.knowledge_base_id == kb.id))
    db.delete(kb)
    db.commit()


def delete_document(db: Session, doc: Document) -> None:
    """删除单篇文档记录及其版本/分块/向量记录，不动用户电脑上的原始文件（Spec 0018）。"""
    kb_id = doc.knowledge_base_id
    chunk_ids = select(Chunk.id).where(Chunk.document_id == doc.id)
    db.execute(delete(EmbeddingRecord).where(EmbeddingRecord.chunk_id.in_(chunk_ids)))
    db.execute(delete(Chunk).where(Chunk.document_id == doc.id))
    db.execute(delete(DocumentSource).where(DocumentSource.document_id == doc.id))
    db.execute(delete(DocumentVersion).where(DocumentVersion.document_id == doc.id))
    db.delete(doc)
    db.flush()

    kb = db.get(KnowledgeBase, kb_id)
    if kb is not None:
        kb.document_count = db.scalar(
            select(func.count(Document.id)).where(Document.knowledge_base_id == kb_id)
        ) or 0
        kb.chunk_count = db.scalar(
            select(func.count(Chunk.id)).where(Chunk.knowledge_base_id == kb_id)
        ) or 0
        if kb.index_status == "indexed":
            kb.index_status = "stale"
    db.commit()


def get_kb_stats(db: Session, kb: KnowledgeBase) -> dict:
    doc_count, last_doc_at = db.execute(
        select(
            func.count(Document.id),
            func.max(Document.updated_at),
        ).where(Document.knowledge_base_id == kb.id)
    ).one()
    chunk_count = db.scalar(
        select(func.count(Chunk.id)).where(Chunk.knowledge_base_id == kb.id)
    )
    return {
        "document_count": doc_count,
        "chunk_count": chunk_count,
        "last_document_at": last_doc_at,
    }
