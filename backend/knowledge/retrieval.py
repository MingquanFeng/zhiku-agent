"""知识检索统一接口与混合检索实现（M-06，PRD 第 9/10 章 / 29.1 Retriever）。"""

import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.knowledge.embedding import EmbeddingProvider, get_provider
from backend.knowledge.models import Chunk, Document, IndexVersion, KnowledgeBase, RetrievalRecord, Setting
from backend.knowledge.reranking import (
    RerankCandidate,
    Reranker,
    rerank_with_fallback,
    resolve_reranker,
)
from backend.knowledge.stores import (
    FullTextIndex,
    SqliteFtsStore,
    SqliteVecStore,
    VectorStore,
)

_RRF_K = 60
_CANDIDATE_MULTIPLIER = 6
_MIN_CANDIDATES = 80
_TERM_RE = re.compile(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+")


class KnowledgeBaseNotFoundError(ValueError):
    """请求作用域内存在不存在的知识库。"""


@dataclass
class RetrievalFilters:
    document_ids: list[int] | None = None
    file_types: list[str] | None = None
    title_keyword: str | None = None
    tags: list[str] | None = None


@dataclass
class RetrievalQuery:
    query: str
    knowledge_base_ids: list[int]
    method: str = "hybrid"  # keyword | vector | hybrid
    top_k: int = 10
    rerank: bool = True
    min_vector_similarity: float | None = None
    filters: RetrievalFilters = field(default_factory=RetrievalFilters)


@dataclass
class RetrievalHit:
    """检索命中结构（PRD 9.6）。"""

    chunk_id: int
    document_id: int
    document_version_id: int
    knowledge_base_id: int
    content: str
    title_path: list[str] | None
    source_location: dict[str, Any]
    retrieval_method: str
    retrieval_score: float
    rerank_score: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class RetrievalResponse:
    query: str
    method: str
    hits: list[RetrievalHit]
    reranked: bool
    rerank_degraded: bool
    degrade_reason: str | None = None
    retrieval_record_id: int | None = None
    latency_ms: float = 0.0


@dataclass
class RetrievalDebugInfo:
    query: str
    query_terms: list[str]
    active_indexes: list[dict[str, Any]]
    keyword_hits: list[RetrievalHit]
    vector_hits: list[RetrievalHit]
    fused_hits: list[RetrievalHit]
    final_hits: list[RetrievalHit]
    reranked: bool
    rerank_degraded: bool
    degrade_reason: str | None
    latency_ms: float


class Retriever(ABC):
    """知识检索统一接口（PRD 29.1）。"""

    @abstractmethod
    def search(self, request: RetrievalQuery) -> RetrievalResponse: ...

    @abstractmethod
    def debug(self, request: RetrievalQuery) -> RetrievalDebugInfo: ...


def analyze_query_terms(query: str) -> list[str]:
    """提取查询中的关键词（保留英文/代码标识符与中文片段，不改动原意）。"""
    seen: set[str] = set()
    terms: list[str] = []
    for tok in _TERM_RE.findall(query):
        low = tok.lower()
        if low not in seen:
            seen.add(low)
            terms.append(tok)
    return terms


def _engine_of(db: Session) -> Engine:
    bind = db.get_bind()
    engine = bind.engine if hasattr(bind, "engine") else bind
    assert isinstance(engine, Engine)
    return engine


def _rrf_fuse(
    keyword_hits: list[RetrievalHit],
    vector_hits: list[RetrievalHit],
    limit: int,
    k: int = _RRF_K,
) -> list[RetrievalHit]:
    """使用 RRF 合并关键词与向量候选并去重。"""
    scores: dict[int, float] = {}
    channels: dict[int, dict[str, float]] = {}
    base_hit: dict[int, RetrievalHit] = {}

    for channel_name, hits in (("keyword", keyword_hits), ("vector", vector_hits)):
        for rank, hit in enumerate(hits, start=1):
            cid = hit.chunk_id
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank)
            ch = channels.setdefault(cid, {})
            ch[f"{channel_name}_score"] = hit.retrieval_score
            ch[f"{channel_name}_rank"] = float(rank)
            base_hit.setdefault(cid, hit)

    ordered_ids = sorted(scores, key=lambda cid: scores[cid], reverse=True)[:limit]
    fused: list[RetrievalHit] = []
    for cid in ordered_ids:
        hit = base_hit[cid]
        fused.append(
            replace(
                hit,
                retrieval_method="hybrid",
                retrieval_score=round(scores[cid], 6),
                metadata={**hit.metadata, "channels": channels[cid]},
            )
        )
    return fused


class HybridRetriever(Retriever):
    """本地混合检索器实现（PRD 29.1 Retriever）。"""

    def __init__(
        self,
        db: Session,
        *,
        vector_store: VectorStore | None = None,
        fts_store: FullTextIndex | None = None,
        reranker: Reranker | None = None,
        provider_loader: Callable[[str], EmbeddingProvider] = get_provider,
    ) -> None:
        self.db = db
        engine = _engine_of(db)
        self.vector_store = vector_store or SqliteVecStore(engine)
        self.fts_store = fts_store or SqliteFtsStore(engine)
        self.reranker = reranker
        self.provider_loader = provider_loader

    def search(self, request: RetrievalQuery) -> RetrievalResponse:
        debug = self._run_pipeline(request)
        record = RetrievalRecord(
            knowledge_base_ids=list(request.knowledge_base_ids),
            query=request.query,
            query_terms=debug.query_terms,
            method=request.method,
            filters={
                "document_ids": request.filters.document_ids,
                "file_types": request.filters.file_types,
                "title_keyword": request.filters.title_keyword,
            },
            top_k=request.top_k,
            reranked=debug.reranked,
            rerank_degraded=debug.rerank_degraded,
            degrade_reason=debug.degrade_reason,
            result_count=len(debug.final_hits),
            results_snapshot=[
                {
                    "chunk_id": h.chunk_id,
                    "document_id": h.document_id,
                    "retrieval_method": h.retrieval_method,
                    "retrieval_score": h.retrieval_score,
                    "rerank_score": h.rerank_score,
                }
                for h in debug.final_hits
            ],
            latency_ms=debug.latency_ms,
        )
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)

        return RetrievalResponse(
            query=request.query,
            method=request.method,
            hits=debug.final_hits,
            reranked=debug.reranked,
            rerank_degraded=debug.rerank_degraded,
            degrade_reason=debug.degrade_reason,
            retrieval_record_id=record.id,
            latency_ms=debug.latency_ms,
        )

    def debug(self, request: RetrievalQuery) -> RetrievalDebugInfo:
        return self._run_pipeline(request)

    def _run_pipeline(self, request: RetrievalQuery) -> RetrievalDebugInfo:
        t0 = time.perf_counter()
        if request.method not in {"keyword", "vector", "hybrid"}:
            raise ValueError(f"unsupported retrieval method: {request.method}")

        kb_ids = list(dict.fromkeys(request.knowledge_base_ids))
        if not kb_ids:
            raise ValueError("knowledge_base_ids must not be empty")

        existing_kbs = set(
            self.db.scalars(
                select(KnowledgeBase.id).where(KnowledgeBase.id.in_(kb_ids))
            )
        )
        missing = [kid for kid in kb_ids if kid not in existing_kbs]
        if missing:
            raise KnowledgeBaseNotFoundError(
                f"knowledge base not found: {missing[0]}"
            )

        active_indexes = list(
            self.db.scalars(
                select(IndexVersion).where(
                    IndexVersion.knowledge_base_id.in_(kb_ids),
                    IndexVersion.status == "active",
                )
            )
        )
        query_terms = analyze_query_terms(request.query)
        candidate_limit = max(_MIN_CANDIDATES, request.top_k * _CANDIDATE_MULTIPLIER)

        if not request.query.strip() or not active_indexes:
            elapsed = round((time.perf_counter() - t0) * 1000, 2)
            return RetrievalDebugInfo(
                query=request.query,
                query_terms=query_terms,
                active_indexes=[self._index_summary(idx) for idx in active_indexes],
                keyword_hits=[],
                vector_hits=[],
                fused_hits=[],
                final_hits=[],
                reranked=False,
                rerank_degraded=False,
                degrade_reason=None,
                latency_ms=elapsed,
            )

        allowed_kb_set = set(kb_ids)
        keyword_hits: list[RetrievalHit] = []
        vector_hits: list[RetrievalHit] = []

        has_filters = bool(
            request.filters.document_ids
            or request.filters.file_types
            or request.filters.title_keyword
            or request.filters.tags
        )
        recall_limit = candidate_limit * 4 if has_filters else candidate_limit

        if request.method in {"keyword", "hybrid"}:
            keyword_hits = self._search_keyword(
                request.query, active_indexes, allowed_kb_set, request.filters, recall_limit
            )
        if request.method in {"vector", "hybrid"}:
            min_sim = (
                request.min_vector_similarity
                if request.min_vector_similarity is not None
                else get_settings().vector_min_similarity
            )
            vector_hits = self._search_vector(
                request.query,
                active_indexes,
                allowed_kb_set,
                request.filters,
                recall_limit,
                min_sim=min_sim,
            )

        if request.method == "keyword":
            candidates = keyword_hits[:candidate_limit]
        elif request.method == "vector":
            candidates = vector_hits[:candidate_limit]
        else:
            candidates = _rrf_fuse(keyword_hits, vector_hits, limit=candidate_limit)

        rerank_inputs = [
            RerankCandidate(
                chunk_id=h.chunk_id,
                content=h.content,
                title_path=list(h.title_path or [])
                or (
                    [str(h.source_location["document_title"])]
                    if h.source_location.get("document_title")
                    else None
                ),
                retrieval_score=h.retrieval_score,
            )
            for h in candidates
        ]
        active_reranker = self.reranker or resolve_reranker(self.db, kb_ids)
        outcome = rerank_with_fallback(
            request.query,
            rerank_inputs,
            request.top_k,
            enabled=request.rerank,
            reranker=active_reranker,
        )

        by_id = {h.chunk_id: h for h in candidates}
        final_hits = [
            replace(by_id[cid], rerank_score=outcome.scores.get(cid))
            for cid in outcome.ordered_ids
        ]

        elapsed = round((time.perf_counter() - t0) * 1000, 2)
        return RetrievalDebugInfo(
            query=request.query,
            query_terms=query_terms,
            active_indexes=[self._index_summary(idx) for idx in active_indexes],
            keyword_hits=keyword_hits[:candidate_limit],
            vector_hits=vector_hits[:candidate_limit],
            fused_hits=candidates,
            final_hits=final_hits,
            reranked=outcome.reranked,
            rerank_degraded=outcome.degraded,
            degrade_reason=outcome.degrade_reason,
            latency_ms=elapsed,
        )

    def _search_keyword(
        self,
        query: str,
        indexes: list[IndexVersion],
        allowed_kb_set: set[int],
        filters: RetrievalFilters,
        limit: int,
    ) -> list[RetrievalHit]:
        raw_scores: dict[int, float] = {}
        for idx in indexes:
            if not idx.fts_table:
                continue
            for m in self.fts_store.search(idx.fts_table, query, limit=limit):
                prev = raw_scores.get(m.chunk_id)
                if prev is None or m.bm25_score > prev:
                    raw_scores[m.chunk_id] = m.bm25_score

        ranked_ids = sorted(raw_scores, key=lambda cid: raw_scores[cid], reverse=True)
        return self._hydrate_and_filter(
            ranked_ids, raw_scores, "keyword", allowed_kb_set, filters, limit
        )

    def _search_vector(
        self,
        query: str,
        indexes: list[IndexVersion],
        allowed_kb_set: set[int],
        filters: RetrievalFilters,
        limit: int,
        *,
        min_sim: float = 0.0,
    ) -> list[RetrievalHit]:
        vec_cache: dict[str, list[float]] = {}
        raw_scores: dict[int, float] = {}
        for idx in indexes:
            if idx.embedding_model not in vec_cache:
                try:
                    provider = self.provider_loader(idx.embedding_model, self.db)  # type: ignore[call-arg]
                except TypeError:
                    provider = self.provider_loader(idx.embedding_model)
                vec_cache[idx.embedding_model] = provider.embed(query)
            q_vec = vec_cache[idx.embedding_model]
            for m in self.vector_store.search(idx.vector_table, q_vec, limit=limit):
                sim = round(1.0 / (1.0 + max(0.0, m.distance)), 6)
                if sim < min_sim:
                    continue
                prev = raw_scores.get(m.vec_rowid)
                if prev is None or sim > prev:
                    raw_scores[m.vec_rowid] = sim

        ranked_ids = sorted(raw_scores, key=lambda cid: raw_scores[cid], reverse=True)
        return self._hydrate_and_filter(
            ranked_ids, raw_scores, "vector", allowed_kb_set, filters, limit
        )

    def _hydrate_and_filter(
        self,
        ordered_chunk_ids: list[int],
        scores: dict[int, float],
        method: str,
        allowed_kb_set: set[int],
        filters: RetrievalFilters,
        limit: int,
    ) -> list[RetrievalHit]:
        if not ordered_chunk_ids:
            return []

        rows = self.db.execute(
            select(Chunk, Document)
            .join(Document, Chunk.document_id == Document.id)
            .where(Chunk.id.in_(ordered_chunk_ids))
        ).all()
        by_chunk_id: dict[int, tuple[Chunk, Document]] = {
            chunk.id: (chunk, doc) for chunk, doc in rows
        }

        doc_filter = set(filters.document_ids) if filters.document_ids else None
        type_filter = (
            {t.lower() for t in filters.file_types} if filters.file_types else None
        )
        title_kw = filters.title_keyword.strip().lower() if filters.title_keyword else None
        tag_filter = {t.strip().lower() for t in (filters.tags or []) if t.strip()} or None
        doc_tags_map: dict[str, list[str]] = {}
        if tag_filter:
            tag_row = self.db.scalar(select(Setting).where(Setting.key == "doc_tags_map"))
            if tag_row and isinstance(tag_row.value, dict):
                doc_tags_map = tag_row.value

        hits: list[RetrievalHit] = []
        for cid in ordered_chunk_ids:
            pair = by_chunk_id.get(cid)
            if pair is None:
                continue
            chunk, doc = pair
            if chunk.knowledge_base_id not in allowed_kb_set:
                continue
            if doc_filter is not None and chunk.document_id not in doc_filter:
                continue
            if type_filter is not None and (doc.file_type or "").lower() not in type_filter:
                continue
            if tag_filter is not None:
                d_tags = {str(x).lower() for x in doc_tags_map.get(str(chunk.document_id), [])}
                if not (tag_filter & d_tags):
                    continue
            if title_kw is not None:
                title_hay = " ".join(
                    [doc.title or "", *(str(p) for p in (chunk.title_path or []))]
                ).lower()
                if title_kw not in title_hay:
                    continue

            hits.append(
                RetrievalHit(
                    chunk_id=chunk.id,
                    document_id=chunk.document_id,
                    document_version_id=chunk.document_version_id,
                    knowledge_base_id=chunk.knowledge_base_id,
                    content=chunk.content,
                    title_path=chunk.title_path,
                    source_location={
                        "document_title": doc.title,
                        "file_name": doc.file_name,
                        "file_type": doc.file_type,
                        "page_start": chunk.page_start,
                        "page_end": chunk.page_end,
                        "source_offset": chunk.source_offset,
                    },
                    retrieval_method=method,
                    retrieval_score=round(scores[cid], 6),
                    rerank_score=None,
                    metadata=dict(chunk.metadata_ or {}),
                )
            )
            if len(hits) >= limit:
                break
        return hits

    @staticmethod
    def _index_summary(idx: IndexVersion) -> dict:
        return {
            "id": idx.id,
            "knowledge_base_id": idx.knowledge_base_id,
            "version": idx.version,
            "embedding_model": idx.embedding_model,
            "chunk_count": idx.chunk_count,
            "fts_table": idx.fts_table,
        }
