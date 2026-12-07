"""索引版本与向量关联记录模型（M-05，PRD 28.1）。"""

from datetime import UTC, datetime

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.storage.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class IndexVersion(Base):
    """索引版本（PRD 8.4：切换 Embedding 模型应建立新索引版本）。

    status: building / active / stale / failed / retired
    """

    __tablename__ = "index_versions"
    __table_args__ = (
        UniqueConstraint("knowledge_base_id", "version", name="uq_index_version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(200), nullable=False)
    embedding_dim: Mapped[int] = mapped_column(nullable=False)
    vector_table: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="building")
    error: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    chunk_count: Mapped[int] = mapped_column(nullable=False, default=0)
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(nullable=True)


class EmbeddingRecord(Base):
    """向量关联记录（PRD 28.1：SQLite 保存业务数据及向量关联标识）。"""

    __tablename__ = "embedding_records"
    __table_args__ = (
        UniqueConstraint("chunk_id", "index_version_id", name="uq_embedding_record"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    chunk_id: Mapped[int] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), nullable=False
    )
    index_version_id: Mapped[int] = mapped_column(
        ForeignKey("index_versions.id", ondelete="CASCADE"), nullable=False
    )
    embedding_model: Mapped[str] = mapped_column(String(200), nullable=False)
    dim: Mapped[int] = mapped_column(nullable=False)
    vec_rowid: Mapped[int] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
