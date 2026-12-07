"""向量存储统一接口（M-05，PRD 29.1 VectorStore）。"""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class VectorMatch:
    vec_rowid: int
    distance: float


class VectorStore(ABC):
    """向量存储统一接口（PRD 8.4）：写入/删除/KNN/过滤/持久化。"""

    @abstractmethod
    def ensure_table(self, table: str, dim: int) -> None:
        """创建（若不存在）向量虚拟表。"""

    @abstractmethod
    def drop_table(self, table: str) -> None:
        """删除向量表。"""

    @abstractmethod
    def upsert(self, table: str, rowid: int, vector: list[float]) -> None:
        """写入/覆盖一条向量。"""

    @abstractmethod
    def delete(self, table: str, rowids: list[int]) -> None:
        """按 rowid 删除向量。"""

    @abstractmethod
    def count(self, table: str) -> int:
        """向量条数。"""

    @abstractmethod
    def search(
        self,
        table: str,
        query_vector: list[float],
        limit: int = 20,
    ) -> list[VectorMatch]:
        """KNN 相似度检索。"""
