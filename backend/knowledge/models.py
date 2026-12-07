"""知识库与 RAG 业务模型（M-01～M-06，PRD 第 4～9 章 / 28.1）。

表：knowledge_bases、settings、documents、document_versions、document_sources、
    ingestion_jobs、ingestion_job_items、chunks、index_versions、
    embedding_records、retrieval_records。
"""

from datetime import UTC, datetime

from sqlalchemy import JSON, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class KnowledgeBase(Base):
    """知识库（PRD 4.2 基础属性）。

    索引状态取值：not_indexed / indexing / indexed / stale / failed。
    """

    __tablename__ = "knowledge_bases"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    icon: Mapped[str | None] = mapped_column(String(100), nullable=True)
    storage_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    index_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="not_indexed"
    )
    embedding_model_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    retrieval_config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rules: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_archived: Mapped[bool] = mapped_column(default=False, nullable=False)
    document_count: Mapped[int] = mapped_column(default=0, nullable=False)
    chunk_count: Mapped[int] = mapped_column(default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=utcnow, onupdate=utcnow, nullable=False
    )

    documents: Mapped[list["Document"]] = relationship(
        back_populates="knowledge_base", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"KnowledgeBase(id={self.id!r}, name={self.name!r})"


class Setting(Base):
    """系统配置（M-01）。"""

    __tablename__ = "settings"
    __table_args__ = (UniqueConstraint("key", name="uq_settings_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), nullable=False)
    value: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        default=utcnow, onupdate=utcnow, nullable=False
    )


# --- 以下模型属于 M-02/M-03，与本模块共库定义以建立外键关系 ---


class Document(Base):
    """文档基础信息（M-03，PRD 6.2）。"""

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    file_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    file_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    language: Mapped[str | None] = mapped_column(String(20), nullable=True)
    author: Mapped[str | None] = mapped_column(String(200), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    current_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("document_versions.id", use_alter=True, ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=utcnow, onupdate=utcnow, nullable=False
    )

    knowledge_base: Mapped[KnowledgeBase] = relationship(back_populates="documents")
    versions: Mapped[list["DocumentVersion"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        foreign_keys="DocumentVersion.document_id",
    )


class DocumentVersion(Base):
    """文档版本（M-03/M-14）。"""

    __tablename__ = "document_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    version: Mapped[int] = mapped_column(nullable=False, default=1)
    parser_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    parse_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    parse_warnings: Mapped[list | None] = mapped_column(JSON, nullable=True)
    parsed_content: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    file_size: Mapped[int | None] = mapped_column(nullable=True)
    file_mtime: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)

    document: Mapped[Document] = relationship(
        back_populates="versions", foreign_keys=[document_id]
    )


class DocumentSource(Base):
    """文档来源（M-02，PRD 5.4 文件管理模式：reference / managed）。"""

    __tablename__ = "document_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(30), nullable=False)
    source_uri: Mapped[str] = mapped_column(String(2048), nullable=False)
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="reference")
    snapshot_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    fetched_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)


class IngestionJob(Base):
    """导入任务（M-02，PRD 5.5 任务状态）。"""

    __tablename__ = "ingestion_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=utcnow, onupdate=utcnow, nullable=False
    )

    items: Mapped[list["IngestionJobItem"]] = relationship(
        back_populates="job", cascade="all, delete-orphan"
    )


class IngestionJobItem(Base):
    """导入子任务（M-02）。"""

    __tablename__ = "ingestion_job_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("ingestion_jobs.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[str] = mapped_column(String(20), nullable=False, default="file")
    source_uri: Mapped[str] = mapped_column(String(2048), nullable=False)
    file_name: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="reference")
    content: Mapped[str | None] = mapped_column(Text, nullable=True)  # paste 类型暂存
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        default=utcnow, onupdate=utcnow, nullable=False
    )

    job: Mapped[IngestionJob] = relationship(back_populates="items")


# --- 以下模型属于 M-04/M-05/M-06（分块、索引、检索） ---


class Chunk(Base):
    """知识片段（M-04，PRD 7.5）。parent_chunk_id 支撑父子分块（PRD 7.6）。"""

    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("document_version_id", "chunk_index", name="uq_chunk_index"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    document_version_id: Mapped[int] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False
    )
    knowledge_base_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), nullable=False
    )
    parent_chunk_id: Mapped[int | None] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), nullable=True
    )
    chunk_index: Mapped[int] = mapped_column(nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    title_path: Mapped[list | None] = mapped_column(JSON, nullable=True)
    page_start: Mapped[int | None] = mapped_column(nullable=True)
    page_end: Mapped[int | None] = mapped_column(nullable=True)
    source_offset: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    token_count: Mapped[int | None] = mapped_column(nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)
    embedding_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)

    document: Mapped[Document] = relationship()


class IndexVersion(Base):
    """索引版本（M-05，PRD 8.4：切换 Embedding 模型应建立新索引版本）。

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
    fts_table: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="building")
    error: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    chunk_count: Mapped[int] = mapped_column(nullable=False, default=0)
    config: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(nullable=True)


class EmbeddingRecord(Base):
    """向量关联记录（M-05，PRD 28.1：SQLite 保存业务数据及向量关联标识）。"""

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


class RetrievalRecord(Base):
    """检索记录（M-06，PRD 28.1：retrieval_records）。"""

    __tablename__ = "retrieval_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    knowledge_base_ids: Mapped[list[int]] = mapped_column(JSON, nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    query_terms: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    method: Mapped[str] = mapped_column(String(20), nullable=False, default="hybrid")
    filters: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    top_k: Mapped[int] = mapped_column(nullable=False, default=10)
    reranked: Mapped[bool] = mapped_column(default=False, nullable=False)
    rerank_degraded: Mapped[bool] = mapped_column(default=False, nullable=False)
    degrade_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    result_count: Mapped[int] = mapped_column(nullable=False, default=0)
    results_snapshot: Mapped[list[dict] | None] = mapped_column(JSON, nullable=True)
    latency_ms: Mapped[float | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
