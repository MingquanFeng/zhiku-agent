"""引用与来源追踪（M-09，PRD 第 14 章 / 29.1 CitationResolver）。

架构约束（PRD 29.2）：
- 引用必须绑定真实存在的 chunk_id / document_version_id，严禁模型虚构出处。
- 文档/版本被删除后保留历史引用记录并标记 available=False（PRD 14.6）。
"""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.agent.context import ContextItem
from backend.agent.models import Citation
from backend.knowledge.models import (
    Chunk,
    Document,
    DocumentSource,
    DocumentVersion,
    KnowledgeBase,
)

_CITATION_TAG_RE = re.compile(r"\[(\d+)\]")
_CLAIM_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]")
_STOP_CHARS = frozenset("的了是在有和与或及也很都把被让给从到对为以根据资料显示表明可以这个那个")


def _compute_sentence_faithfulness(answer: str, citation_idx: int, chunk_text: str) -> float:
    """计算回答中携带 [citation_idx] 的语句与源 Chunk 的实词支撑重合度（Spec 0020）。"""
    tag = f"[{citation_idx}]"
    sentences = [s.strip() for s in re.split(r"[。！？\n]+", answer or "") if tag in s]
    if not sentences or not chunk_text:
        return 1.0
    claim_text = " ".join(re.sub(r"\[\d+\]", "", s) for s in sentences)
    claim_tokens = {t.lower() for t in _CLAIM_TOKEN_RE.findall(claim_text) if t not in _STOP_CHARS}
    if not claim_tokens:
        return 1.0
    src_tokens = {t.lower() for t in _CLAIM_TOKEN_RE.findall(chunk_text)}
    overlap = len(claim_tokens & src_tokens) / max(1, len(claim_tokens))
    return round(min(1.0, overlap * 1.25), 3)


@dataclass
class CitationDetail:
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


def extract_used_indices(answer: str, max_index: int) -> list[int]:
    """提取回答中实际出现的合法 [N] 编号（去重保序，过滤越界编号）。"""
    seen: set[int] = set()
    ordered: list[int] = []
    for raw in _CITATION_TAG_RE.findall(answer or ""):
        idx = int(raw)
        if 1 <= idx <= max_index and idx not in seen:
            seen.add(idx)
            ordered.append(idx)
    return ordered


def create_citations_for_answer(
    db: Session,
    *,
    run_id: int,
    message_id: int | None,
    answer: str,
    context_items: list[ContextItem],
    allowed_kb_ids: list[int],
) -> list[Citation]:
    """校验并持久化回答中引用到的真实片段；过滤未授权或不存在的片段。"""
    if not context_items:
        return []

    used = extract_used_indices(answer, len(context_items))
    if not used:
        return []

    by_index = {item.index: item for item in context_items}
    candidate_chunk_ids = [by_index[i].hit.chunk_id for i in used]

    # 程序化校验 chunk 在数据库真实存在且属于当前授权知识库作用域
    rows = db.execute(
        select(Chunk, Document)
        .outerjoin(Document, Document.id == Chunk.document_id)
        .where(
            Chunk.id.in_(candidate_chunk_ids),
            Chunk.knowledge_base_id.in_(allowed_kb_ids),
        )
    ).all()
    valid_chunks = {c.id: (c, d) for c, d in rows}

    created: list[Citation] = []
    for idx in used:
        hit = by_index[idx].hit
        pair = valid_chunks.get(hit.chunk_id)
        if pair is None:
            continue
        chunk, doc = pair
        faithfulness = _compute_sentence_faithfulness(answer, idx, chunk.content)
        cit = Citation(
            run_id=run_id,
            message_id=message_id,
            knowledge_base_id=chunk.knowledge_base_id,
            document_id=chunk.document_id,
            document_version_id=chunk.document_version_id,
            chunk_id=chunk.id,
            citation_index=idx,
            quote=chunk.content[:400],
            locator={
                "document_title": doc.title if doc else (hit.source_location or {}).get("document_title"),
                "file_name": doc.file_name if doc else None,
                "file_type": doc.file_type if doc else None,
                "title_path": chunk.title_path or [],
                "page_start": chunk.page_start,
                "page_end": chunk.page_end,
                "source_offset": chunk.source_offset or {},
                "faithfulness_score": faithfulness,
                "verified": faithfulness >= 0.25,
            },
        )
        db.add(cit)
        created.append(cit)

    db.flush()
    return created


def get_citation_detail(db: Session, citation_id: int) -> CitationDetail | None:
    """查询引用详情与原文定位；若原片段/版本已删除，返回 available=False（PRD 14.6）。"""
    cit = db.get(Citation, citation_id)
    if cit is None:
        return None

    chunk = db.get(Chunk, cit.chunk_id) if cit.chunk_id is not None else None
    doc = db.get(Document, cit.document_id) if cit.document_id is not None else None
    ver = (
        db.get(DocumentVersion, cit.document_version_id)
        if cit.document_version_id is not None
        else None
    )
    kb = (
        db.get(KnowledgeBase, cit.knowledge_base_id)
        if cit.knowledge_base_id is not None
        else None
    )
    src = (
        db.execute(
            select(DocumentSource)
            .where(DocumentSource.document_id == cit.document_id)
            .order_by(DocumentSource.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if cit.document_id is not None
        else None
    )

    available = chunk is not None and doc is not None and ver is not None
    reason = None if available else "原始文档或片段版本已被删除，当前仅保留历史引用快照。"

    locator = dict(cit.locator or {})
    return CitationDetail(
        id=cit.id,
        run_id=cit.run_id,
        citation_index=cit.citation_index,
        available=available,
        unavailable_reason=reason,
        knowledge_base_id=cit.knowledge_base_id,
        knowledge_base_name=kb.name if kb else None,
        document_id=cit.document_id,
        document_name=(doc.file_name or doc.title) if doc else None,
        document_version_id=cit.document_version_id,
        version_number=ver.version if ver else None,
        chunk_id=cit.chunk_id,
        title_path=(chunk.title_path if chunk else locator.get("title_path")),
        quote=cit.quote,
        full_content=chunk.content if chunk else None,
        source_uri=src.source_uri if src else None,
        locator=locator,
    )
