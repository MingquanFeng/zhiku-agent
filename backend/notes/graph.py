"""知识图谱构建与查询服务（M-11，PRD 17.2～17.5）。"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.knowledge.models import Chunk, Document, KnowledgeBase
from backend.notes.models import KnowledgeEdge, KnowledgeNode, Note


def _get_or_create_node(
    db: Session,
    *,
    kb_id: int,
    name: str,
    node_type: str,
    source_document_id: int | None = None,
) -> KnowledgeNode:
    existing = db.execute(
        select(KnowledgeNode).where(
            KnowledgeNode.knowledge_base_id == kb_id,
            KnowledgeNode.name == name,
            KnowledgeNode.node_type == node_type,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    node = KnowledgeNode(
        knowledge_base_id=kb_id,
        name=name[:200],
        node_type=node_type,
        source_document_id=source_document_id,
    )
    db.add(node)
    db.flush()
    return node


def _ensure_edge(
    db: Session,
    *,
    kb_id: int,
    source_id: int,
    target_id: int,
    relation_type: str,
    status: str = "suggested",
) -> KnowledgeEdge:
    existing = db.execute(
        select(KnowledgeEdge).where(
            KnowledgeEdge.knowledge_base_id == kb_id,
            KnowledgeEdge.source_node_id == source_id,
            KnowledgeEdge.target_node_id == target_id,
            KnowledgeEdge.relation_type == relation_type,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    edge = KnowledgeEdge(
        knowledge_base_id=kb_id,
        source_node_id=source_id,
        target_node_id=target_id,
        relation_type=relation_type,
        status=status,
    )
    db.add(edge)
    db.flush()
    return edge


def build_kb_graph(db: Session, kb_id: int) -> dict:
    """从知识库文档标题层级与笔记自动抽取节点与建议关系边。"""
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise ValueError(f"knowledge base {kb_id} not found")

    docs = list(
        db.scalars(select(Document).where(Document.knowledge_base_id == kb_id))
    )
    for doc in docs:
        doc_node = _get_or_create_node(
            db,
            kb_id=kb_id,
            name=doc.title,
            node_type="document",
            source_document_id=doc.id,
        )
        chunks = list(
            db.scalars(select(Chunk).where(Chunk.document_id == doc.id).limit(20))
        )
        seen_concepts: set[str] = set()
        for c in chunks:
            for heading in c.title_path or []:
                h = heading.strip()
                if not h or h in seen_concepts or h == doc.title:
                    continue
                seen_concepts.add(h)
                c_node = _get_or_create_node(
                    db, kb_id=kb_id, name=h, node_type="concept"
                )
                _ensure_edge(
                    db,
                    kb_id=kb_id,
                    source_id=c_node.id,
                    target_id=doc_node.id,
                    relation_type="belongs_to",
                    status="suggested",
                )

    notes = list(
        db.scalars(select(Note).where(Note.knowledge_base_id == kb_id))
    )
    for note in notes:
        note_node = _get_or_create_node(
            db, kb_id=kb_id, name=note.title, node_type="note"
        )
        for tag in note.tags or []:
            t = tag.strip()
            if not t:
                continue
            tag_node = _get_or_create_node(
                db, kb_id=kb_id, name=t, node_type="concept"
            )
            _ensure_edge(
                db,
                kb_id=kb_id,
                source_id=note_node.id,
                target_id=tag_node.id,
                relation_type="related",
                status="suggested",
            )

    db.commit()
    return get_kb_graph(db, kb_id)


def get_kb_graph(db: Session, kb_id: int, query: str | None = None) -> dict:
    """查询知识库图谱节点与关系边（支持按关键词过滤节点）。"""
    nodes = list(
        db.scalars(
            select(KnowledgeNode)
            .where(KnowledgeNode.knowledge_base_id == kb_id)
            .order_by(KnowledgeNode.id)
        )
    )
    if query:
        q = query.strip().lower()
        nodes = [n for n in nodes if q in n.name.lower()]
    node_ids = {n.id for n in nodes}
    edges = list(
        db.scalars(
            select(KnowledgeEdge)
            .where(KnowledgeEdge.knowledge_base_id == kb_id)
            .order_by(KnowledgeEdge.id)
        )
    )
    if query:
        edges = [
            e
            for e in edges
            if e.source_node_id in node_ids or e.target_node_id in node_ids
        ]
    return {
        "knowledge_base_id": kb_id,
        "nodes": [
            {
                "id": n.id,
                "name": n.name,
                "node_type": n.node_type,
                "source_document_id": n.source_document_id,
            }
            for n in nodes
        ],
        "edges": [
            {
                "id": e.id,
                "source_node_id": e.source_node_id,
                "target_node_id": e.target_node_id,
                "relation_type": e.relation_type,
                "status": e.status,
            }
            for e in edges
        ],
    }
