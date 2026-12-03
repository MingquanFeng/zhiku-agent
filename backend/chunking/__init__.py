"""zhiku-agent 文档分块（M-04）。"""

from backend.chunking.base import ChunkData, ChunkParams, DocumentChunker
from backend.chunking.heading import HeadingChunker
from backend.chunking.models import Chunk

DEFAULT_CHUNKER = HeadingChunker()

__all__ = [
    "ChunkData",
    "ChunkParams",
    "DocumentChunker",
    "HeadingChunker",
    "Chunk",
    "DEFAULT_CHUNKER",
]
