"""zhiku-agent Embedding 模型管理（M-05）。"""

from backend.embedding.base import EmbeddingProvider, EmbeddingResult
from backend.embedding.hash_provider import HashEmbedding

# 默认本地提供方（PRD 8.3 本地模式：内容不出本机、支持离线索引）
DEFAULT_PROVIDER = HashEmbedding()

PROVIDERS: dict[str, type[EmbeddingProvider]] = {
    HashEmbedding.name: HashEmbedding,
}


def get_provider(name: str) -> EmbeddingProvider:
    cls = PROVIDERS.get(name)
    if cls is None:
        raise ValueError(f"unknown embedding provider: {name}")
    return cls()


__all__ = [
    "EmbeddingProvider",
    "EmbeddingResult",
    "HashEmbedding",
    "DEFAULT_PROVIDER",
    "get_provider",
]
