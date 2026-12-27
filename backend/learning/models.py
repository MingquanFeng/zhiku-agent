"""学习辅助数据模型（M-12，PRD 18.2～18.7）。

严守 PRD 18.6：不得仅因用户阅读过文档就自动判定已掌握，掌握度仅由学习测试/复习结果更新。
"""

from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base
from backend.knowledge.models import utcnow


class LearningPlan(Base):
    """学习计划表。"""

    __tablename__ = "learning_plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    goal: Mapped[str] = mapped_column(String(500), nullable=False)
    level: Mapped[str] = mapped_column(String(32), default="intermediate", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)

    items: Mapped[list["LearningItem"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )
    cards: Mapped[list["ReviewCard"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan"
    )


class LearningItem(Base):
    """知识点学习条目表。"""

    __tablename__ = "learning_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("learning_plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    source_chunk_id: Mapped[int | None] = mapped_column(
        ForeignKey("chunks.id", ondelete="SET NULL"), nullable=True
    )
    # status: pending | learning | mastered
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    mastery_score: Mapped[int] = mapped_column(default=0, nullable=False)

    plan: Mapped[LearningPlan] = relationship(back_populates="items")


class ReviewCard(Base):
    """间隔重复复习卡片与测试题表。"""

    __tablename__ = "review_cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    plan_id: Mapped[int] = mapped_column(
        ForeignKey("learning_plans.id", ondelete="CASCADE"), nullable=False, index=True
    )
    learning_item_id: Mapped[int | None] = mapped_column(
        ForeignKey("learning_items.id", ondelete="SET NULL"), nullable=True
    )
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    source_chunk_id: Mapped[int | None] = mapped_column(
        ForeignKey("chunks.id", ondelete="SET NULL"), nullable=True
    )
    review_count: Mapped[int] = mapped_column(default=0, nullable=False)
    correct_count: Mapped[int] = mapped_column(default=0, nullable=False)
    last_reviewed_at: Mapped[datetime | None] = mapped_column(nullable=True)
    next_review_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)

    plan: Mapped[LearningPlan] = relationship(back_populates="cards")
