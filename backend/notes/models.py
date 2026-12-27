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
