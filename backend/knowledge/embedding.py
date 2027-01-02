"""Embedding 提供方统一接口与本地确定性实现（M-05，PRD 8.2/8.3/29.1）。"""

import hashlib
import json
import re
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass

from collections import OrderedDict
from urllib.parse import urlparse

from backend.core import secrets
from backend.core.config import apply_runtime_overrides, get_settings

_TOKENS_PER_BUCKET = 2
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]")
_VECTOR_CACHE: "OrderedDict[tuple[str, str], list[float]]" = OrderedDict()
_VECTOR_CACHE_MAX = 8192


def is_loopback_url(url: str) -> bool:
    if not url:
        return True
    host = (urlparse(url).hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1"}


def _cache_get(model_key: str, text: str) -> list[float] | None:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    key = (model_key, digest)
    vec = _VECTOR_CACHE.get(key)
    if vec is not None:
        _VECTOR_CACHE.move_to_end(key)
    return vec


def _cache_put(model_key: str, text: str, vec: list[float]) -> None:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    key = (model_key, digest)
    _VECTOR_CACHE[key] = vec
    _VECTOR_CACHE.move_to_end(key)
    while len(_VECTOR_CACHE) > _VECTOR_CACHE_MAX:
        _VECTOR_CACHE.popitem(last=False)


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
    """OpenAI / Ollama 兼容 `/embeddings` 适配器（支持按内容哈希增量向量缓存，Spec 0020）。"""

    name = "openai-embedding"
    dim = 1536

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        provider_tag: str = "openai",
        timeout_seconds: float = 30.0,
    ) -> None:
        cfg = get_settings()
        default_url = "http://127.0.0.1:11434/v1" if provider_tag == "ollama" else cfg.llm_base_url
        self.base_url = (base_url or cfg.embedding_base_url or default_url).rstrip("/")
        self.api_key = api_key if api_key is not None else cfg.llm_api_key
        self.model = model or ("bge-m3" if provider_tag == "ollama" else cfg.embedding_model)
        self.provider_tag = provider_tag
        self.name = f"{provider_tag}:{self.model}"
        self.timeout_seconds = timeout_seconds

    def embed_batch(self, texts: list[str]) -> EmbeddingResult:
        if not texts:
            return EmbeddingResult(dim=self.dim, vectors=[], model=self.name)

        cached_vectors: list[list[float] | None] = []
        missing_indices: list[int] = []
        missing_texts: list[str] = []
        for idx, t in enumerate(texts):
            hit = _cache_get(self.name, t)
            cached_vectors.append(hit)
            if hit is None:
                missing_indices.append(idx)
                missing_texts.append(t)

        if missing_texts:
            payload = json.dumps({"model": self.model, "input": missing_texts}).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            req = urllib.request.Request(
                f"{self.base_url}/embeddings", data=payload, method="POST", headers=headers
            )
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            items = sorted(body.get("data") or [], key=lambda x: x.get("index", 0))
            fetched = [list(map(float, item["embedding"])) for item in items]
            for pos, vec in zip(missing_indices, fetched, strict=True):
                cached_vectors[pos] = vec
                _cache_put(self.name, texts[pos], vec)

        vectors = [v for v in cached_vectors if v is not None]
        dim = len(vectors[0]) if vectors else self.dim
        self.dim = dim
        return EmbeddingResult(dim=dim, vectors=vectors, model=self.name)


DEFAULT_PROVIDER = HashEmbedding()

PROVIDERS: dict[str, type[EmbeddingProvider]] = {
    HashEmbedding.name: HashEmbedding,
    "openai-embedding": OpenAICompatibleEmbedding,
}


def resolve_runtime_settings(db=None):
    overrides = None
    if db is not None:
        from sqlalchemy import select
        from backend.knowledge.models import Setting

        row = db.execute(select(Setting).where(Setting.key == "runtime_overrides")).scalar_one_or_none()
        overrides = row.value if row else None
    return apply_runtime_overrides(
        get_settings(),
        overrides,
        keychain_api_key=secrets.get_llm_api_key(),
    )


def is_kb_local_only(kb) -> bool:
    if kb is None:
        return False
    rcfg = kb.retrieval_config or {}
    return bool(isinstance(rcfg, dict) and rcfg.get("local_only"))


def resolve_embedding_provider(db=None, kb_id: int | None = None) -> EmbeddingProvider:
    """根据全局运行配置与知识库独立配置/隐私锁解析实际 EmbeddingProvider（Spec 0020）。"""
    cfg = resolve_runtime_settings(db)
    kb = None
    if db is not None and kb_id is not None:
        from backend.knowledge.models import KnowledgeBase

        kb = db.get(KnowledgeBase, kb_id)

    kb_ecfg = (kb.embedding_model_config or {}) if kb is not None and isinstance(kb.embedding_model_config, dict) else {}
    provider_type = str(kb_ecfg.get("provider") or cfg.embedding_provider or "hash").lower()
    base_url = str(kb_ecfg.get("base_url") or cfg.embedding_base_url or "")
    model = str(kb_ecfg.get("model") or cfg.embedding_model or "")

    if provider_type in {"hash", "hash-embedding", "local"}:
        return HashEmbedding()

    eff_url = base_url or ("http://127.0.0.1:11434/v1" if provider_type == "ollama" else cfg.llm_base_url)
    # 纯本地隐私锁：严禁向非回环公网地址发送文档片段
    if is_kb_local_only(kb) and not is_loopback_url(eff_url):
        return HashEmbedding()

    if provider_type == "ollama":
        return OpenAICompatibleEmbedding(
            base_url=eff_url,
            api_key=cfg.llm_api_key or "ollama",
            model=model or "bge-m3",
            provider_tag="ollama",
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    if provider_type in {"openai", "openai-embedding"}:
        if not cfg.llm_api_key and not is_loopback_url(eff_url):
            return HashEmbedding()
        return OpenAICompatibleEmbedding(
            base_url=eff_url,
            api_key=cfg.llm_api_key,
            model=model or "text-embedding-3-small",
            provider_tag="openai",
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    return HashEmbedding()


def get_provider(name: str, db=None) -> EmbeddingProvider:
    if name == HashEmbedding.name or name == "hash":
        return HashEmbedding()
    if name.startswith("ollama:"):
        cfg = resolve_runtime_settings(db)
        return OpenAICompatibleEmbedding(
            base_url=cfg.embedding_base_url or "http://127.0.0.1:11434/v1",
            api_key=cfg.llm_api_key or "ollama",
            model=name.split(":", 1)[1],
            provider_tag="ollama",
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    if name.startswith("openai:"):
        cfg = resolve_runtime_settings(db)
        return OpenAICompatibleEmbedding(
            base_url=cfg.embedding_base_url or cfg.llm_base_url,
            api_key=cfg.llm_api_key,
            model=name.split(":", 1)[1],
            provider_tag="openai",
            timeout_seconds=cfg.llm_timeout_seconds,
        )
    cls = PROVIDERS.get(name)
    if cls is None:
        raise ValueError(f"unknown embedding provider: {name}")
    return cls()
