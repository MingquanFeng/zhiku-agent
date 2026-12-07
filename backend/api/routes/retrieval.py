"""知识检索与重排序接口（M-06，PRD 27.4）。

POST /api/v1/retrieval/search  执行知识检索（关键词 / 向量 / 混合 + 重排序）
POST /api/v1/retrieval/debug   检索调试（输出分路召回、RRF 融合与重排序过程）
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.core.db import get_db
from backend.knowledge.retrieval import (
    HybridRetriever,
    KnowledgeBaseNotFoundError,
    RetrievalFilters,
    RetrievalHit,
    RetrievalQuery,
)

router = APIRouter(prefix="/api/v1/retrieval", tags=["retrieval"])


class RetrievalFiltersIn(BaseModel):
    document_ids: list[int] | None = None
    file_types: list[str] | None = None
    title_keyword: str | None = Field(default=None, max_length=200)


class RetrievalSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    knowledge_base_ids: list[int] = Field(min_length=1)
    method: Literal["keyword", "vector", "hybrid"] = "hybrid"
    top_k: int = Field(default=10, ge=1, le=100)
    rerank: bool = True
    filters: RetrievalFiltersIn = Field(default_factory=RetrievalFiltersIn)


class RetrievalHitOut(BaseModel):
    chunk_id: int
    document_id: int
    document_version_id: int
    knowledge_base_id: int
    content: str
    title_path: list[str] | None
    source_location: dict
    retrieval_method: str
    retrieval_score: float
    rerank_score: float | None
    metadata: dict


class RetrievalSearchResponse(BaseModel):
    query: str
    method: str
    total: int
    hits: list[RetrievalHitOut]
    reranked: bool
    rerank_degraded: bool
    degrade_reason: str | None = None
    retrieval_record_id: int | None = None
    latency_ms: float


class RetrievalDebugResponse(BaseModel):
    query: str
    query_terms: list[str]
    active_indexes: list[dict]
    keyword_hits: list[RetrievalHitOut]
    vector_hits: list[RetrievalHitOut]
    fused_hits: list[RetrievalHitOut]
    final_hits: list[RetrievalHitOut]
    reranked: bool
    rerank_degraded: bool
    degrade_reason: str | None = None
    latency_ms: float


def _to_query(payload: RetrievalSearchRequest) -> RetrievalQuery:
    return RetrievalQuery(
        query=payload.query,
        knowledge_base_ids=payload.knowledge_base_ids,
        method=payload.method,
        top_k=payload.top_k,
        rerank=payload.rerank,
        filters=RetrievalFilters(
            document_ids=payload.filters.document_ids,
            file_types=payload.filters.file_types,
            title_keyword=payload.filters.title_keyword,
        ),
    )


def _to_hit_out(hit: RetrievalHit) -> RetrievalHitOut:
    return RetrievalHitOut(
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        document_version_id=hit.document_version_id,
        knowledge_base_id=hit.knowledge_base_id,
        content=hit.content,
        title_path=hit.title_path,
        source_location=hit.source_location,
        retrieval_method=hit.retrieval_method,
        retrieval_score=hit.retrieval_score,
        rerank_score=hit.rerank_score,
        metadata=hit.metadata,
    )


@router.post("/search", response_model=RetrievalSearchResponse)
def search_knowledge(
    payload: RetrievalSearchRequest, db: Session = Depends(get_db)
) -> RetrievalSearchResponse:
    """执行知识检索（M-06，PRD 9.3 / 27.4）。"""
    retriever = HybridRetriever(db)
    try:
        res = retriever.search(_to_query(payload))
    except KnowledgeBaseNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return RetrievalSearchResponse(
        query=res.query,
        method=res.method,
        total=len(res.hits),
        hits=[_to_hit_out(h) for h in res.hits],
        reranked=res.reranked,
        rerank_degraded=res.rerank_degraded,
        degrade_reason=res.degrade_reason,
        retrieval_record_id=res.retrieval_record_id,
        latency_ms=res.latency_ms,
    )


@router.post("/debug", response_model=RetrievalDebugResponse)
def debug_retrieval(
    payload: RetrievalSearchRequest, db: Session = Depends(get_db)
) -> RetrievalDebugResponse:
    """检索调试：返回各检索通道与融合/重排明细（M-06，PRD 27.4）。"""
    retriever = HybridRetriever(db)
    try:
        info = retriever.debug(_to_query(payload))
    except KnowledgeBaseNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return RetrievalDebugResponse(
        query=info.query,
        query_terms=info.query_terms,
        active_indexes=info.active_indexes,
        keyword_hits=[_to_hit_out(h) for h in info.keyword_hits],
        vector_hits=[_to_hit_out(h) for h in info.vector_hits],
        fused_hits=[_to_hit_out(h) for h in info.fused_hits],
        final_hits=[_to_hit_out(h) for h in info.final_hits],
        reranked=info.reranked,
        rerank_degraded=info.rerank_degraded,
        degrade_reason=info.degrade_reason,
        latency_ms=info.latency_ms,
    )
