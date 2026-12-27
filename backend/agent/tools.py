"""Knowledge Agent 只读检索工具封装（M-07，PRD 第 12 章）。

所有工具强制受限于 allowed_kb_ids 作用域，不直接暴露 SQL 操作（PRD 29.2）。
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.knowledge.models import Chunk, Document
from backend.knowledge.retrieval import HybridRetriever, RetrievalHit, RetrievalQuery


class KnowledgeToolbox:
    """绑定会话与授权知识库范围的工具集。"""

    def __init__(self, db: Session, allowed_kb_ids: list[int]) -> None:
        self.db = db
        self.allowed_kb_ids = list(allowed_kb_ids)
        self._retriever = HybridRetriever(db)

    def search_knowledge(
        self,
        query: str,
        *,
        method: str = "hybrid",
        top_k: int = 5,
    ) -> list[RetrievalHit]:
        res = self._retriever.search(
            RetrievalQuery(
                query=query,
                knowledge_base_ids=self.allowed_kb_ids,
                method=method,
                top_k=top_k,
                rerank=True,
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

        neighbors = self.db.execute(
            select(Chunk, Document)
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.document_version_id == anchor.document_version_id,
                Chunk.chunk_index >= anchor.chunk_index - window,
                Chunk.chunk_index <= anchor.chunk_index + window,
                Chunk.id != anchor.id,
            )
            .order_by(Chunk.chunk_index)
        ).all()

        return [
            RetrievalHit(
                chunk_id=c.id,
                document_id=c.document_id,
                document_version_id=c.document_version_id,
                knowledge_base_id=c.knowledge_base_id,
                content=c.content,
                title_path=c.title_path,
                source_location={
                    "page_start": c.page_start,
                    "page_end": c.page_end,
                    "source_offset": c.source_offset,
                },
                retrieval_method="neighbor",
                retrieval_score=0.5,
                metadata={"file_name": doc.file_name, "file_type": doc.file_type},
            )
            for c, doc in neighbors
        ]
