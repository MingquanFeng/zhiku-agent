"""Embedding 提供方统一接口与本地确定性实现（M-05，PRD 8.2/8.3/29.1）。"""

import hashlib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

_TOKENS_PER_BUCKET = 2
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")


@dataclass
class EmbeddingResult:
    dim: int
    vectors: list[list[float]]
    model: str


class EmbeddingProvider(ABC):
    """Embedding 模型统一接口：本地/云端实现可插拔（PRD 8.2/8.3）。"""

    name: str = "embedding"
    dim: int = 0

    @abstractmethod
    def embed_batch(self, texts: list[str]) -> EmbeddingResult:
        """批量生成向量（PRD 8.2）。"""

    def embed(self, text: str) -> list[float]:
        return self.embed_batch([text]).vectors[0]


class HashEmbedding(EmbeddingProvider):
    """确定性哈希 Embedding（MVP 本地零依赖实现，供离线索引与测试使用）。"""

    name: str = "hash-embedding"
    dim: int = 256

    def __init__(self, dim: int = 256) -> None:
        self.dim = dim

    def embed_batch(self, texts: list[str]) -> EmbeddingResult:
        return EmbeddingResult(
            dim=self.dim,
            vectors=[self._embed_one(t) for t in texts],
            model=self.name,
        )

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = _TOKEN_RE.findall(text.lower())
        for i in range(len(tokens)):
            for span in (tokens[i : i + 1], tokens[i : i + _TOKENS_PER_BUCKET]):
                if span:
                    vec[self._bucket(" ".join(span))] += 1.0
        norm = sum(v * v for v in vec) ** 0.5
        if norm > 0:
            vec = [v / norm for v in vec]
        return vec

    def _bucket(self, token: str) -> int:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        return int.from_bytes(digest[:4], "little") % self.dim


DEFAULT_PROVIDER = HashEmbedding()

PROVIDERS: dict[str, type[EmbeddingProvider]] = {
    HashEmbedding.name: HashEmbedding,
}


def get_provider(name: str) -> EmbeddingProvider:
    cls = PROVIDERS.get(name)
    if cls is None:
        raise ValueError(f"unknown embedding provider: {name}")
    return cls()
