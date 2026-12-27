"""评估系统数据模型（M-17，PRD 25.2～25.6）。"""

from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.db import Base
from backend.knowledge.models import utcnow


class EvalCase(Base):
    """标准评估用例表（eval_cases）。"""

    __tablename__ = "eval_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    case_code: Mapped[str] = mapped_column(String(64), nullable=False)
    # category: retrieval | qa | abstention | safety
    category: Mapped[str] = mapped_column(String(32), default="qa", nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    expected_keywords: Mapped[list | None] = mapped_column(JSON, nullable=True)
    expect_abstention: Mapped[bool] = mapped_column(default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class EvalRun(Base):
    """评估执行与实验对比记录表（eval_runs）。"""

    __tablename__ = "eval_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False, index=True
    )
    strategy: Mapped[str] = mapped_column(String(32), default="hybrid", nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    chunk_strategy: Mapped[str] = mapped_column(String(64), nullable=False)
    total_cases: Mapped[int] = mapped_column(default=0, nullable=False)
    passed_cases: Mapped[int] = mapped_column(default=0, nullable=False)
    hit_rate_at_5: Mapped[float] = mapped_column(default=0.0, nullable=False)
    mrr: Mapped[float] = mapped_column(default=0.0, nullable=False)
    citation_validity: Mapped[float] = mapped_column(default=0.0, nullable=False)
    abstention_accuracy: Mapped[float] = mapped_column(default=0.0, nullable=False)
    avg_latency_ms: Mapped[float] = mapped_column(default=0.0, nullable=False)
    details: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
