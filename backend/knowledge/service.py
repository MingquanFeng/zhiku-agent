"""知识库 CRUD 服务（M-01，PRD 4.3）。"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.chunking.models import Chunk
from backend.knowledge.models import Document, KnowledgeBase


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
    """删除知识库记录及其索引数据（ORM 级联 + 向量虚表清理），不动用户原始文件（PRD 4.3）。"""
    from backend.indexing.service import cleanup_kb_indexes

    cleanup_kb_indexes(db, kb.id)
    db.delete(kb)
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
