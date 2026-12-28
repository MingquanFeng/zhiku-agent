"""Embedding 提供方统一接口与本地确定性实现（M-05，PRD 8.2/8.3/29.1）。"""

import hashlib
import json
import re
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass

from backend.core.config import get_settings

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


class OpenAICompatibleEmbedding(EmbeddingProvider):
    """OpenAI / Ollama 兼容 `/embeddings` 适配器（PRD 8.2/8.3）。"""

    name = "openai-embedding"
    dim = 1536

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        cfg = get_settings()
        self.base_url = (base_url or cfg.llm_base_url).rstrip("/")
        self.api_key = api_key if api_key is not None else cfg.llm_api_key
        self.model = model or cfg.embedding_model
        self.timeout_seconds = timeout_seconds

    def embed_batch(self, texts: list[str]) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(dim=self.dim, vectors=[], model=self.model)
        payload = json.dumps({"model": self.model, "input": texts}).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(
            f"{self.base_url}/embeddings", data=payload, method="POST", headers=headers
        )
        with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        items = sorted(body.get("data") or [], key=lambda x: x.get("index", 0))
        vectors = [list(map(float, item["embedding"])) for item in items]
        dim = len(vectors[0]) if vectors else self.dim
        self.dim = dim
        return EmbeddingResult(dim=dim, vectors=vectors, model=self.model)


DEFAULT_PROVIDER = HashEmbedding()

PROVIDERS: dict[str, type[EmbeddingProvider]] = {
    HashEmbedding.name: HashEmbedding,
    OpenAICompatibleEmbedding.name: OpenAICompatibleEmbedding,
}


def get_provider(name: str) -> EmbeddingProvider:
    cls = PROVIDERS.get(name)
    if cls is None:
        raise ValueError(f"unknown embedding provider: {name}")
    return cls()
