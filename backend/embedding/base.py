"""Embedding 提供方统一接口（M-05，PRD 29.1 EmbeddingProvider）。

架构约束（PRD 8.4）：不同模型产生的向量不得混用；
切换模型建立新索引版本（由 indexing 服务负责）。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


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
