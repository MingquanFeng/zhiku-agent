"""zhiku-agent 索引管理（M-05）。"""

from backend.indexing.base import VectorMatch, VectorStore
from backend.indexing.models import EmbeddingRecord, IndexVersion
from backend.indexing.service import (
    IndexInProgressError,
    build_index,
    cleanup_kb_indexes,
    create_index_job,
    get_active_index,
    run_index_job,
)
from backend.indexing.sqlite_vec_store import SqliteVecStore

__all__ = [
    "VectorStore",
    "VectorMatch",
    "IndexVersion",
    "EmbeddingRecord",
    "SqliteVecStore",
    "IndexInProgressError",
    "build_index",
    "cleanup_kb_indexes",
    "create_index_job",
    "get_active_index",
    "run_index_job",
]
