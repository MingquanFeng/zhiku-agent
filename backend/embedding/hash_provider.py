"""确定性哈希 Embedding（M-05 本地零依赖实现）。

用途：MVP 离线索引与管道打通。语义质量有限，供本地模式开发调试；
正式语义检索接入 BGE/Qwen3-Embedding 等模型时替换（接口不变，PRD 8.2）。
"""

import hashlib

from backend.embedding.base import EmbeddingProvider, EmbeddingResult

_TOKENS_PER_BUCKET = 2  # 2 个 token 一个桶，增强相邻词共存信息


class HashEmbedding(EmbeddingProvider):
    def __init__(self, dim: int = 256) -> None:
        self.dim = dim
        self.name = "hash-embedding"

    def embed_batch(self, texts: list[str]) -> EmbeddingResult:
        vectors = [self._embed_one(t) for t in texts]
        return EmbeddingResult(dim=self.dim, vectors=vectors, model=self.name)

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = [t for t in _simple_tokenize(text) if t]
        for i in range(len(tokens)):
            # 单词桶 + 相邻二元桶，保留局部顺序信息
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


def _simple_tokenize(text: str) -> list[str]:
    """中英混合分词：英文/数字按词，中文按单字。"""
    import re

    parts = re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]", text.lower())
    return parts
