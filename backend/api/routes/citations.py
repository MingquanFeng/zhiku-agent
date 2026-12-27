"""引用与来源追踪接口（M-09，PRD 27.4）。

GET /api/v1/citations/{id}  获取引用详情、原文片段与定位信息
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.agent.citations import get_citation_detail
from backend.core.db import get_db

router = APIRouter(prefix="/api/v1/citations", tags=["citations"])


class CitationDetailOut(BaseModel):
    id: int
    run_id: int
    citation_index: int
    available: bool
    unavailable_reason: str | None
    knowledge_base_id: int | None
    knowledge_base_name: str | None
    document_id: int | None
    document_name: str | None
    document_version_id: int | None
    version_number: int | None
    chunk_id: int | None
    title_path: list[str] | None
    quote: str
    full_content: str | None
    source_uri: str | None
    locator: dict


@router.get("/{citation_id}", response_model=CitationDetailOut)
def read_citation(
    citation_id: int, db: Session = Depends(get_db)
) -> CitationDetailOut:
    """获取引用详情及原文定位（M-09，PRD 14.3/14.6）。"""
    detail = get_citation_detail(db, citation_id)
    if detail is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"citation {citation_id} not found"
        )
    return CitationDetailOut(
        id=detail.id,
        run_id=detail.run_id,
        citation_index=detail.citation_index,
        available=detail.available,
        unavailable_reason=detail.unavailable_reason,
        knowledge_base_id=detail.knowledge_base_id,
        knowledge_base_name=detail.knowledge_base_name,
        document_id=detail.document_id,
        document_name=detail.document_name,
        document_version_id=detail.document_version_id,
        version_number=detail.version_number,
        chunk_id=detail.chunk_id,
        title_path=detail.title_path,
        quote=detail.quote,
        full_content=detail.full_content,
        source_uri=detail.source_uri,
        locator=detail.locator,
    )
