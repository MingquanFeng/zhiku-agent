"""知识笔记数据模型（M-11，PRD 16.4/16.6）。

严格记录 origin_type，区分用户笔记与 Agent 生成内容。
"""

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base
from backend.knowledge.models import utcnow


class Note(Base):
    """知识笔记表。"""

    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="SET NULL"), nullable=True
    )
    run_id: Mapped[int | None] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # origin_type: user_note | agent_summary | agent_research
    origin_type: Mapped[str] = mapped_column(
        String(32), default="user_note", nullable=False
    )
    tags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    source_citation_ids: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=utcnow, onupdate=utcnow, nullable=False
    )


class KnowledgeNode(Base):
    """知识图谱节点（M-11，PRD 17.2/17.5）。"""

    __tablename__ = "knowledge_nodes"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    # node_type: document | concept | note
    node_type: Mapped[str] = mapped_column(String(32), default="concept", nullable=False)
    source_document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class KnowledgeEdge(Base):
    """知识图谱关系边（M-11，PRD 17.3/17.4）。"""

    __tablename__ = "knowledge_edges"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_node_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_nodes.id", ondelete="CASCADE"), nullable=False
    )
    target_node_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_nodes.id", ondelete="CASCADE"), nullable=False
    )
    # relation_type: belongs_to | related | references | depends_on
    relation_type: Mapped[str] = mapped_column(String(32), default="related", nullable=False)
    # status: suggested | confirmed
    status: Mapped[str] = mapped_column(String(20), default="suggested", nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
