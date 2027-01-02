"""Knowledge Agent 只读检索与细粒度阅读工具箱（M-07，PRD 第 12 章 / Spec 0020）。

所有工具强制受限于 allowed_kb_ids（及可选 allowed_document_ids）作用域，不直接暴露 SQL 操作（PRD 29.2）。
任何工具异常或越权拦截均返回结构化 JSON 字符串回执，防止上游 Tool-Calling 缺少回执报 400。
"""

import json
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.knowledge.models import Chunk, Document, DocumentVersion
from backend.knowledge.retrieval import (
    HybridRetriever,
    RetrievalFilters,
    RetrievalHit,
    RetrievalQuery,
)
from backend.notes.models import KnowledgeEdge, KnowledgeNode, Note


class KnowledgeToolbox:
    """绑定会话与授权知识库范围的细粒度工具集（10 大工具 + Small-to-Big 父块回溯）。"""

    def __init__(
        self,
        db: Session,
        allowed_kb_ids: list[int],
        *,
        allowed_document_ids: list[int] | None = None,
    ) -> None:
        self.db = db
        self.allowed_kb_ids = list(allowed_kb_ids)
        self.allowed_document_ids = list(allowed_document_ids) if allowed_document_ids else None
        self._retriever = HybridRetriever(db)

    def _chunk_to_hit(self, c: Chunk, doc: Document, method: str, score: float = 0.55) -> RetrievalHit:
        return RetrievalHit(
            chunk_id=c.id,
            document_id=c.document_id,
            document_version_id=c.document_version_id,
            knowledge_base_id=c.knowledge_base_id,
            content=c.content,
            title_path=c.title_path or [doc.title],
            source_location={
                "document_title": doc.title,
                "file_name": doc.file_name,
                "file_type": doc.file_type,
                "page_start": c.page_start,
                "page_end": c.page_end,
                "source_offset": c.source_offset,
            },
            retrieval_method=method,
            retrieval_score=score,
            metadata={"file_name": doc.file_name, "file_type": doc.file_type},
        )

    def search_knowledge(
        self,
        query: str,
        *,
        method: str = "hybrid",
        top_k: int = 5,
        document_ids: list[int] | None = None,
        tags: list[str] | None = None,
    ) -> list[RetrievalHit]:
        eff_docs = document_ids or self.allowed_document_ids
        if self.allowed_document_ids and document_ids:
            eff_docs = [d for d in document_ids if d in self.allowed_document_ids]
        res = self._retriever.search(
            RetrievalQuery(
                query=query,
                knowledge_base_ids=self.allowed_kb_ids,
                method=method if method in {"hybrid", "keyword", "vector"} else "hybrid",
                top_k=max(1, min(int(top_k), 12)),
                rerank=True,
                filters=RetrievalFilters(document_ids=eff_docs, tags=tags),
            )
        )
        return res.hits

    def get_related_chunks(self, chunk_id: int, window: int = 1) -> list[RetrievalHit]:
        """读取同文档版本下的相邻片段，用于上下文扩展。"""
        anchor = self.db.execute(
            select(Chunk).where(
                Chunk.id == chunk_id,
                Chunk.knowledge_base_id.in_(self.allowed_kb_ids),
            )
        ).scalar_one_or_none()
        if anchor is None:
            return []
        if self.allowed_document_ids and anchor.document_id not in self.allowed_document_ids:
            return []

        win = max(1, min(int(window), 3))
        neighbors = self.db.execute(
            select(Chunk, Document)
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.document_version_id == anchor.document_version_id,
                Chunk.chunk_index >= anchor.chunk_index - win,
                Chunk.chunk_index <= anchor.chunk_index + win,
                Chunk.id != anchor.id,
            )
            .order_by(Chunk.chunk_index)
        ).all()

        return [
            self._chunk_to_hit(c, doc, "neighbor", 0.52)
            for c, doc in neighbors
            if not bool((c.metadata_ or {}).get("is_parent"))
        ]

    def read_parent_section(self, chunk_id: int) -> list[RetrievalHit]:
        """Small-to-Big：由命中的子片段向上回溯完整的父章节块（Spec 0020）。"""
        child = self.db.scalar(
            select(Chunk).where(
                Chunk.id == chunk_id,
                Chunk.knowledge_base_id.in_(self.allowed_kb_ids),
            )
        )
        if child is None or child.parent_chunk_id is None:
            return []
        row = self.db.execute(
            select(Chunk, Document)
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.id == child.parent_chunk_id,
                Chunk.knowledge_base_id.in_(self.allowed_kb_ids),
            )
        ).first()
        if row is None:
            return []
        parent_chunk, doc = row
        return [self._chunk_to_hit(parent_chunk, doc, "parent_section", 0.62)]

    def expand_hits_with_parents(self, hits: list[RetrievalHit], max_parent_tokens: int = 1200) -> list[RetrievalHit]:
        """当命中子块具有适中长度的父章节时，自动补充完整上下文而不丢失子块引用精度。"""
        out: list[RetrievalHit] = list(hits)
        seen_ids = {h.chunk_id for h in hits}
        for h in hits[:4]:
            ch = self.db.get(Chunk, h.chunk_id)
            if ch is None or ch.parent_chunk_id is None or ch.parent_chunk_id in seen_ids:
                continue
            parent = self.db.get(Chunk, ch.parent_chunk_id)
            doc = self.db.get(Document, h.document_id)
            if parent and doc and (parent.token_count or len(parent.content) // 2) <= max_parent_tokens:
                seen_ids.add(parent.id)
                out.append(self._chunk_to_hit(parent, doc, "parent_expand", round(h.retrieval_score * 0.95, 4)))
        return out

    def list_documents(self, keyword: str = "", limit: int = 20) -> list[dict]:
        stmt = select(Document).where(Document.knowledge_base_id.in_(self.allowed_kb_ids))
        if self.allowed_document_ids:
            stmt = stmt.where(Document.id.in_(self.allowed_document_ids))
        if keyword.strip():
            kw = f"%{keyword.strip()}%"
            stmt = stmt.where(Document.title.ilike(kw) | Document.file_name.ilike(kw))
        docs = list(self.db.scalars(stmt.order_by(Document.id.asc()).limit(max(1, min(limit, 50)))))
        return [
            {"document_id": d.id, "title": d.title, "file_name": d.file_name, "file_type": d.file_type}
            for d in docs
        ]

    def get_document_outline(self, document_id: int) -> list[dict]:
        doc = self.db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.knowledge_base_id.in_(self.allowed_kb_ids),
            )
        )
        if doc is None or (self.allowed_document_ids and doc.id not in self.allowed_document_ids):
            return []
        ver = self.db.get(DocumentVersion, doc.current_version_id) if doc.current_version_id else None
        blocks = ((ver.parsed_content or {}).get("blocks") or []) if ver else []
        outline = [
            {"level": b.get("level") or 1, "text": b.get("text", ""), "page": b.get("page")}
            for b in blocks
            if b.get("type") == "heading"
        ]
        return outline[:60]

    def read_document_section(self, document_id: int, heading_keyword: str = "", limit: int = 4) -> list[RetrievalHit]:
        doc = self.db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.knowledge_base_id.in_(self.allowed_kb_ids),
            )
        )
        if doc is None or (self.allowed_document_ids and doc.id not in self.allowed_document_ids):
            return []
        stmt = select(Chunk).where(Chunk.document_id == doc.id)
        if doc.current_version_id is not None:
            stmt = stmt.where(Chunk.document_version_id == doc.current_version_id)
        chunks = list(self.db.scalars(stmt.order_by(Chunk.chunk_index.asc())))
        kw = heading_keyword.strip().lower()
        matched: list[RetrievalHit] = []
        for c in chunks:
            if bool((c.metadata_ or {}).get("is_parent")):
                continue
            hay = " ".join(str(x) for x in (c.title_path or [])).lower()
            if not kw or kw in hay or kw in c.content.lower():
                matched.append(self._chunk_to_hit(c, doc, "read_section", 0.6))
                if len(matched) >= max(1, min(limit, 8)):
                    break
        return matched

    def read_document_page(self, document_id: int, page_number: int) -> list[RetrievalHit]:
        doc = self.db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.knowledge_base_id.in_(self.allowed_kb_ids),
            )
        )
        if doc is None or (self.allowed_document_ids and doc.id not in self.allowed_document_ids):
            return []
        stmt = select(Chunk).where(
            Chunk.document_id == doc.id,
            Chunk.page_start <= page_number,
            Chunk.page_end >= page_number,
        )
        if doc.current_version_id is not None:
            stmt = stmt.where(Chunk.document_version_id == doc.current_version_id)
        chunks = list(self.db.scalars(stmt.order_by(Chunk.chunk_index.asc()).limit(6)))
        return [self._chunk_to_hit(c, doc, "read_page", 0.6) for c in chunks]

    def search_notes(self, keyword: str = "", limit: int = 5) -> list[dict]:
        stmt = select(Note).where(Note.knowledge_base_id.in_(self.allowed_kb_ids))
        if keyword.strip():
            kw = f"%{keyword.strip()}%"
            stmt = stmt.where(Note.title.ilike(kw) | Note.content.ilike(kw))
        notes = list(self.db.scalars(stmt.order_by(Note.updated_at.desc()).limit(max(1, min(limit, 10)))))
        return [
            {"note_id": n.id, "title": n.title, "origin_type": n.origin_type, "snippet": n.content[:300]}
            for n in notes
        ]

    def query_knowledge_graph(self, concept: str, limit: int = 10) -> dict:
        kw = concept.strip().lower()
        nodes = list(
            self.db.scalars(
                select(KnowledgeNode).where(KnowledgeNode.knowledge_base_id.in_(self.allowed_kb_ids))
            )
        )
        matched_nodes = [n for n in nodes if not kw or kw in n.name.lower()][:limit]
        matched_ids = {n.id for n in matched_nodes}
        node_names = {n.id: n.name for n in nodes}
        edges = list(
            self.db.scalars(
                select(KnowledgeEdge).where(KnowledgeEdge.knowledge_base_id.in_(self.allowed_kb_ids))
            )
        )
        rel_edges = [
            {
                "source": node_names.get(e.source_node_id, f"#{e.source_node_id}"),
                "relation": e.relation_type,
                "target": node_names.get(e.target_node_id, f"#{e.target_node_id}"),
            }
            for e in edges
            if e.source_node_id in matched_ids or e.target_node_id in matched_ids
        ][: limit * 2]
        return {
            "nodes": [{"name": n.name, "type": n.node_type} for n in matched_nodes],
            "relations": rel_edges,
        }

    @staticmethod
    def tool_schemas() -> list[dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "search_knowledge",
                    "description": "在当前授权知识库中执行混合/关键词/语义检索，返回相关原始知识片段。",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "检索查询语句"},
                            "method": {"type": "string", "enum": ["hybrid", "keyword", "vector"]},
                            "top_k": {"type": "integer", "default": 5},
                        },
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "list_documents",
                    "description": "列出当前知识库内的文档目录清单（含 document_id 与标题）。",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "keyword": {"type": "string", "default": ""},
                            "limit": {"type": "integer", "default": 20},
                        },
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_document_outline",
                    "description": "读取指定文档的多级章节目录结构。",
                    "parameters": {
                        "type": "object",
                        "properties": {"document_id": {"type": "integer"}},
                        "required": ["document_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_document_section",
                    "description": "按章节标题关键词精读某篇文档中的对应章节原文片段。",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "document_id": {"type": "integer"},
                            "heading_keyword": {"type": "string"},
                        },
                        "required": ["document_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "read_parent_section",
                    "description": "由命中的细粒度子块（chunk_id）向上读取完整父章节内容。",
                    "parameters": {
                        "type": "object",
                        "properties": {"chunk_id": {"type": "integer"}},
                        "required": ["chunk_id"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "query_knowledge_graph",
                    "description": "查询知识图谱中与某概念相关的实体与语义关系。",
                    "parameters": {
                        "type": "object",
                        "properties": {"concept": {"type": "string"}},
                        "required": ["concept"],
                    },
                },
            },
        ]

    def dispatch_tool(self, name: str, arguments: dict) -> tuple[str, list[RetrievalHit]]:
        """安全分发工具调用，任何分支均保证返回合法 JSON 字符串回执，严防 400。"""
        try:
            if name == "search_knowledge":
                hits = self.search_knowledge(
                    str(arguments.get("query") or ""),
                    method=str(arguments.get("method") or "hybrid"),
                    top_k=int(arguments.get("top_k") or 5),
                )
                summary = [
                    {
                        "chunk_id": h.chunk_id,
                        "document_id": h.document_id,
                        "title": " / ".join(h.title_path or []),
                        "snippet": h.content[:280],
                    }
                    for h in hits
                ]
                return json.dumps({"ok": True, "hits": summary}, ensure_ascii=False), hits
            if name == "list_documents":
                docs = self.list_documents(
                    keyword=str(arguments.get("keyword") or ""),
                    limit=int(arguments.get("limit") or 20),
                )
                return json.dumps({"ok": True, "documents": docs}, ensure_ascii=False), []
            if name == "get_document_outline":
                outline = self.get_document_outline(int(arguments["document_id"]))
                return json.dumps({"ok": True, "outline": outline}, ensure_ascii=False), []
            if name == "read_document_section":
                hits = self.read_document_section(
                    int(arguments["document_id"]),
                    heading_keyword=str(arguments.get("heading_keyword") or ""),
                )
                summary = [{"chunk_id": h.chunk_id, "snippet": h.content[:320]} for h in hits]
                return json.dumps({"ok": True, "chunks": summary}, ensure_ascii=False), hits
            if name == "read_parent_section":
                hits = self.read_parent_section(int(arguments["chunk_id"]))
                summary = [{"chunk_id": h.chunk_id, "snippet": h.content[:400]} for h in hits]
                return json.dumps({"ok": True, "parent": summary}, ensure_ascii=False), hits
            if name == "get_related_chunks":
                hits = self.get_related_chunks(
                    int(arguments["chunk_id"]),
                    window=int(arguments.get("window") or 1),
                )
                summary = [{"chunk_id": h.chunk_id, "snippet": h.content[:280]} for h in hits]
                return json.dumps({"ok": True, "neighbors": summary}, ensure_ascii=False), hits
            if name == "query_knowledge_graph":
                graph_data = self.query_knowledge_graph(str(arguments.get("concept") or ""))
                return json.dumps({"ok": True, **graph_data}, ensure_ascii=False), []
            if name == "search_notes":
                notes = self.search_notes(str(arguments.get("keyword") or ""))
                return json.dumps({"ok": True, "notes": notes}, ensure_ascii=False), []
            return json.dumps({"ok": False, "error": f"unknown tool: {name}"}, ensure_ascii=False), []
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"ok": False, "error": str(exc)[:300]}, ensure_ascii=False), []
