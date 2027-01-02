"""知识图谱构建与查询服务（M-11，PRD 17.2～17.5 / Spec 0020 LightRAG 双擎实体关系抽取）。"""

import json
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.llm import OpenAICompatibleLLMClient, get_llm_client
from backend.knowledge.embedding import (
    is_kb_local_only,
    is_loopback_url,
    resolve_runtime_settings,
)
from backend.knowledge.models import Chunk, Document, KnowledgeBase
from backend.notes.models import KnowledgeEdge, KnowledgeNode, Note

_ENTITY_TERM_RE = re.compile(r"《([^《》]{2,24})》|「([^「」]{2,24})」|\b([A-Z][A-Za-z0-9_-]{2,24})\b")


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
    """从全格式文档结构、核心术语共现及 LLM 实体三元组抽取构建知识图谱（Spec 0020）。"""
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise ValueError(f"knowledge base {kb_id} not found")

    kb_root = _get_or_create_node(db, kb_id=kb_id, name=kb.name, node_type="knowledge_base")
    docs = list(
        db.scalars(select(Document).where(Document.knowledge_base_id == kb_id))
    )
    sample_snippets: list[str] = []
    doc_concept_map: dict[int, list[KnowledgeNode]] = {}

    for doc in docs:
        doc_node = _get_or_create_node(
            db,
            kb_id=kb_id,
            name=doc.title,
            node_type="document",
            source_document_id=doc.id,
        )
        _ensure_edge(
            db,
            kb_id=kb_id,
            source_id=doc_node.id,
            target_id=kb_root.id,
            relation_type="belongs_to",
            status="suggested",
        )
        stmt = select(Chunk).where(Chunk.document_id == doc.id)
        if doc.current_version_id is not None:
            stmt = stmt.where(Chunk.document_version_id == doc.current_version_id)
        chunks = list(db.scalars(stmt.order_by(Chunk.chunk_index.asc()).limit(24)))
        if chunks and len(sample_snippets) < 10:
            sample_snippets.append(f"《{doc.title}》：{chunks[0].content[:260]}")

        seen_concepts: set[str] = set()
        term_counter: Counter[str] = Counter()
        for c in chunks:
            for heading in c.title_path or []:
                h = str(heading).strip()
                if h and h != doc.title and len(h) <= 48:
                    seen_concepts.add(h)
            for m in _ENTITY_TERM_RE.finditer(c.content):
                cand = (m.group(1) or m.group(2) or m.group(3) or "").strip()
                if cand and cand != doc.title:
                    term_counter[cand] += 1

        for top_term, _cnt in term_counter.most_common(4):
            seen_concepts.add(top_term)

        doc_nodes_list: list[KnowledgeNode] = []
        for h in list(seen_concepts)[:8]:
            c_node = _get_or_create_node(
                db, kb_id=kb_id, name=h, node_type="concept", source_document_id=doc.id
            )
            doc_nodes_list.append(c_node)
            _ensure_edge(
                db,
                kb_id=kb_id,
                source_id=c_node.id,
                target_id=doc_node.id,
                relation_type="belongs_to",
                status="suggested",
            )
        doc_concept_map[doc.id] = doc_nodes_list

    # LightRAG 式 LLM 语义实体关系三元组抽取（在线/本地 Ollama 可用且符合隐私锁时触发）
    cfg = resolve_runtime_settings(db)
    client = get_llm_client(cfg)
    can_use_llm = isinstance(client, OpenAICompatibleLLMClient) and (
        not is_kb_local_only(kb) or is_loopback_url(cfg.llm_base_url)
    )
    if can_use_llm and sample_snippets:
        try:
            res = client.chat(
                [
                    {
                        "role": "system",
                        "content": (
                            "你是知识图谱三元组抽取器。请从给定资料中抽取最多 10 条高价值实体关系。"
                            "严格输出 JSON 数组，每项格式："
                            '{"source":"实体A","relation":"depends_on|related|references","target":"实体B"}，不要解释。'
                        ),
                    },
                    {"role": "user", "content": "\n".join(sample_snippets[:8])},
                ],
                temperature=0.1,
                max_tokens=800,
            )
            m = re.search(r"\[.*\]", res.content, re.DOTALL)
            if m:
                triples = json.loads(m.group(0))
                if isinstance(triples, list):
                    for tr in triples[:12]:
                        if not isinstance(tr, dict):
                            continue
                        s_name = str(tr.get("source") or "").strip()[:80]
                        t_name = str(tr.get("target") or "").strip()[:80]
                        rel = str(tr.get("relation") or "related").strip()
                        if rel not in {"belongs_to", "related", "references", "depends_on"}:
                            rel = "related"
                        if s_name and t_name and s_name != t_name:
                            sn = _get_or_create_node(db, kb_id=kb_id, name=s_name, node_type="concept")
                            tn = _get_or_create_node(db, kb_id=kb_id, name=t_name, node_type="concept")
                            _ensure_edge(
                                db,
                                kb_id=kb_id,
                                source_id=sn.id,
                                target_id=tn.id,
                                relation_type=rel,
                                status="suggested",
                            )
        except Exception:  # noqa: BLE001
            pass

    notes = list(
        db.scalars(select(Note).where(Note.knowledge_base_id == kb_id))
    )
    for note in notes:
        note_node = _get_or_create_node(
            db, kb_id=kb_id, name=note.title, node_type="note"
        )
        _ensure_edge(
            db,
            kb_id=kb_id,
            source_id=note_node.id,
            target_id=kb_root.id,
            relation_type="belongs_to",
            status="suggested",
        )
        for tag in note.tags or []:
            t = str(tag).strip()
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
