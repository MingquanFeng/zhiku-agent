"""知识整理与维护核心服务（M-11 / M-14）。

包含知识库健康检查、重复检测、文档版本管理、单文档增量刷新、关联文档发现与自动摘要沉淀。
严守 PRD 20.7：仅只读检查与安全增量更新，绝不未经授权删除用户原始资料。
"""

import difflib
import hashlib
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core import secrets
from backend.core.config import apply_runtime_overrides, get_settings
from backend.core.llm import get_llm_client
from backend.knowledge.ingestion import _create_chunks, _refresh_kb_counts
from backend.knowledge.models import (
    Chunk,
    Document,
    DocumentSource,
    DocumentVersion,
    IndexVersion,
    KnowledgeBase,
    Setting,
)
from backend.knowledge.parsers import get_parser
from backend.knowledge.retrieval import HybridRetriever, RetrievalQuery
from backend.notes.models import Note


def check_kb_health(db: Session, kb_id: int) -> dict:
    """执行知识库健康检查（PRD 20.6）。"""
    kb = db.get(KnowledgeBase, kb_id)
    if kb is None:
        raise ValueError(f"knowledge base {kb_id} not found")

    docs = list(
        db.scalars(select(Document).where(Document.knowledge_base_id == kb_id))
    )
    chunks = list(
        db.scalars(select(Chunk).where(Chunk.knowledge_base_id == kb_id))
    )
    active_idx = db.execute(
        select(IndexVersion).where(
            IndexVersion.knowledge_base_id == kb_id,
            IndexVersion.status == "active",
        )
    ).scalar_one_or_none()
    active_ver_str = (
        f"{active_idx.embedding_model}@v{active_idx.version}" if active_idx else None
    )

    issues: list[dict] = []
    missing_files: list[dict] = []
    unindexed_docs: set[int] = set()
    hash_groups: dict[str, list[dict]] = defaultdict(list)
    current_ver_ids = {d.current_version_id for d in docs if d.current_version_id}
    doc_chunk_counts: dict[int, int] = defaultdict(int)
    for c in chunks:
        if c.document_version_id in current_ver_ids:
            doc_chunk_counts[c.document_id] += 1

    for doc in docs:
        if doc.content_hash:
            hash_groups[doc.content_hash].append({"document_id": doc.id, "title": doc.title})

        ver = (
            db.get(DocumentVersion, doc.current_version_id)
            if doc.current_version_id
            else None
        )
        if ver is None or ver.parse_status != "complete":
            if ver is not None and ver.parse_status == "partial":
                warn_detail = (
                    f"（{ver.parse_warnings[0]}）" if ver.parse_warnings else ""
                )
                if doc_chunk_counts.get(doc.id, 0) == 0:
                    msg = f"文档「{doc.title}」未提取到任何文本{warn_detail}"
                else:
                    msg = f"文档「{doc.title}」部分页面无文本{warn_detail}，其余内容已正常解析"
            else:
                msg = f"文档「{doc.title}」解析未完成或状态异常"
            issues.append(
                {
                    "code": "parse_incomplete",
                    "severity": "warning",
                    "message": msg,
                    "document_id": doc.id,
                }
            )

        sources = list(
            db.scalars(select(DocumentSource).where(DocumentSource.document_id == doc.id))
        )
        for src in sources:
            if src.source_type == "file":
                raw_path = src.source_uri.removeprefix("file://")
                if not Path(raw_path).expanduser().is_file():
                    missing_files.append(
                        {"document_id": doc.id, "title": doc.title, "path": raw_path}
                    )
                    issues.append(
                        {
                            "code": "missing_source_file",
                            "severity": "warning",
                            "message": f"文档「{doc.title}」的原始文件不存在：{raw_path}",
                            "document_id": doc.id,
                        }
                    )

    for c in chunks:
        if c.document_version_id not in current_ver_ids:
            issues.append(
                {
                    "code": "orphan_chunk",
                    "severity": "info",
                    "message": f"片段 #{c.id} 属于历史版本，非当前有效版本",
                    "document_id": c.document_id,
                    "chunk_id": c.id,
                }
            )
            continue
        if active_ver_str is None or c.embedding_version != active_ver_str:
            unindexed_docs.add(c.document_id)

    duplicate_groups = [
        {"content_hash": h, "documents": items}
        for h, items in hash_groups.items()
        if len(items) > 1
    ]
    for grp in duplicate_groups:
        titles = "、".join(d["title"] for d in grp["documents"])
        issues.append(
            {
                "code": "duplicate_content",
                "severity": "info",
                "message": f"检测到重复内容文档：{titles}",
            }
        )

    if kb.index_status != "indexed" or unindexed_docs:
        issues.append(
            {
                "code": "index_stale_or_incomplete",
                "severity": "warning",
                "message": f"知识库索引状态为 {kb.index_status}，有 {len(unindexed_docs)} 篇文档待重建/增量索引",
            }
        )

    return {
        "knowledge_base_id": kb.id,
        "index_status": kb.index_status,
        "document_count": len(docs),
        "chunk_count": len(chunks),
        "healthy": len(issues) == 0,
        "issues": issues,
        "duplicate_groups": duplicate_groups,
        "missing_files": missing_files,
        "unindexed_document_ids": sorted(unindexed_docs),
    }


def list_document_versions(db: Session, doc: Document) -> list[dict]:
    """查询文档历史版本记录（PRD 20.4）。"""
    rows = list(
        db.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == doc.id)
            .order_by(DocumentVersion.version.desc())
        )
    )
    return [
        {
            "id": v.id,
            "document_id": v.document_id,
            "version": v.version,
            "parser_name": v.parser_name,
            "parser_version": v.parser_version,
            "parse_status": v.parse_status,
            "is_current": v.id == doc.current_version_id,
            "created_at": v.created_at,
        }
        for v in rows
    ]


def refresh_document(db: Session, doc: Document) -> dict:
    """检查源文件哈希并在变更时增量创建新版本与新片段（PRD 20.2/20.3）。"""
    cur_ver = (
        db.get(DocumentVersion, doc.current_version_id)
        if doc.current_version_id
        else None
    )
    cur_ver_num = cur_ver.version if cur_ver else 1

    src = db.execute(
        select(DocumentSource).where(DocumentSource.document_id == doc.id)
    ).scalar_one_or_none()
    if src is None or src.source_type != "file":
        return {
            "changed": False,
            "reason": "non_file_source",
            "document_id": doc.id,
            "version": cur_ver_num,
        }

    path = Path(src.source_uri.removeprefix("file://")).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"source file not found: {path}")

    data = path.read_bytes()
    new_hash = hashlib.sha256(data).hexdigest()
    if new_hash == doc.content_hash:
        return {
            "changed": False,
            "reason": "unchanged",
            "document_id": doc.id,
            "version": cur_ver_num,
        }

    parser = get_parser(path.name)
    parsed = parser.parse(data, path.name)
    if parsed.quality == "failed":
        raise ValueError("; ".join(parsed.parse_warnings) or "parse failed")

    next_ver_num = cur_ver_num + 1
    new_ver = DocumentVersion(
        document_id=doc.id,
        version=next_ver_num,
        parser_name=parsed.parser_name,
        parser_version=parsed.parser_version,
        parse_status=parsed.quality,
        parse_warnings=parsed.parse_warnings or None,
        parsed_content=parsed.to_dict(),
    )
    db.add(new_ver)
    db.flush()

    doc.current_version_id = new_ver.id
    doc.content_hash = new_hash
    doc.title = parsed.title
    _create_chunks(db, doc, new_ver, parsed.to_dict())

    kb = db.get(KnowledgeBase, doc.knowledge_base_id)
    if kb is not None and kb.index_status == "indexed":
        kb.index_status = "stale"
    db.commit()
    _refresh_kb_counts(db, doc.knowledge_base_id)

    return {
        "changed": True,
        "reason": "updated",
        "document_id": doc.id,
        "version": next_ver_num,
    }


def find_related_documents(db: Session, doc: Document, limit: int = 5) -> list[dict]:
    """发现同知识库内的关联文档（M-11）。"""
    res = HybridRetriever(db).search(
        RetrievalQuery(
            query=doc.title,
            knowledge_base_ids=[doc.knowledge_base_id],
            method="hybrid",
            top_k=limit * 3,
            rerank=False,
            min_vector_similarity=0.0,
        )
    )
    seen: set[int] = {doc.id}
    related: list[dict] = []
    for hit in res.hits:
        if hit.document_id in seen:
            continue
        other = db.get(Document, hit.document_id)
        if other is None:
            continue
        seen.add(other.id)
        related.append(
            {
                "document_id": other.id,
                "title": other.title,
                "file_type": other.file_type,
                "score": round(float(hit.retrieval_score), 4),
            }
        )
        if len(related) >= limit:
            break
    return related


def summarize_document(db: Session, doc: Document) -> Note:
    """基于文档当前版本生成摘要并沉淀为 agent_summary 笔记（M-11，PRD 16.2）。"""
    stmt = (
        select(Chunk)
        .where(Chunk.document_id == doc.id)
        .order_by(Chunk.chunk_index)
        .limit(6)
    )
    if doc.current_version_id is not None:
        stmt = (
            select(Chunk)
            .where(Chunk.document_version_id == doc.current_version_id)
            .order_by(Chunk.chunk_index)
            .limit(6)
        )
    chunks = list(db.scalars(stmt))
    if not chunks:
        raise ValueError("document has no chunks to summarize")

    evidence_lines = [
        f"[{i + 1}] {doc.title}\n{c.content}" for i, c in enumerate(chunks)
    ]
    override_row = db.execute(
        select(Setting).where(Setting.key == "runtime_overrides")
    ).scalar_one_or_none()
    cfg = apply_runtime_overrides(
        get_settings(),
        override_row.value if override_row else None,
        keychain_api_key=secrets.get_llm_api_key(),
    )
    client = get_llm_client(cfg)
    resp = client.chat(
        [
            {
                "role": "system",
                "content": "你是知识整理助手，请基于提供的文档片段提炼简洁、准确的结构化中文摘要。",
            },
            {
                "role": "user",
                "content": (
                    f"请总结文档《{doc.title}》的核心要点：\n\n"
                    + "\n\n".join(evidence_lines)
                ),
            },
        ]
    )

    note = Note(
        knowledge_base_id=doc.knowledge_base_id,
        title=f"摘要：{doc.title}",
        content=resp.content.strip(),
        origin_type="agent_summary",
        tags=[doc.file_type] if doc.file_type else ["summary"],
        source_citation_ids=[],
    )
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def _render_version_text(ver: DocumentVersion | None) -> str:
    if ver is None:
        return ""
    blocks = (ver.parsed_content or {}).get("blocks") or []
    lines: list[str] = []
    for b in blocks:
        kind = b.get("type")
        txt = str(b.get("text") or "").strip()
        if not txt:
            continue
        if kind == "heading":
            lvl = int(b.get("level") or 1)
            lines.append(f"{'#' * max(1, min(lvl, 6))} {txt}")
        else:
            lines.append(txt)
    return "\n\n".join(lines)


def diff_document_versions(
    db: Session, doc: Document, from_version: int, to_version: int
) -> dict:
    """对比同一文档两个历史版本的正文 Unified Diff（PRD 20.4 / Spec 0020）。"""
    v_from = db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.document_id == doc.id,
            DocumentVersion.version == from_version,
        )
    )
    v_to = db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.document_id == doc.id,
            DocumentVersion.version == to_version,
        )
    )
    if v_from is None or v_to is None:
        raise ValueError("specified document version not found")
    a_lines = _render_version_text(v_from).splitlines()
    b_lines = _render_version_text(v_to).splitlines()
    diff_lines = list(
        difflib.unified_diff(
            a_lines,
            b_lines,
            fromfile=f"v{from_version}",
            tofile=f"v{to_version}",
            lineterm="",
        )
    )
    added = sum(1 for ln in diff_lines if ln.startswith("+") and not ln.startswith("+++"))
    removed = sum(1 for ln in diff_lines if ln.startswith("-") and not ln.startswith("---"))
    return {
        "document_id": doc.id,
        "from_version": from_version,
        "to_version": to_version,
        "added_lines": added,
        "removed_lines": removed,
        "diff": "\n".join(diff_lines[:400]),
    }


def rollback_document_version(db: Session, doc: Document, version_id: int) -> dict:
    """将文档当前活跃版本安全回滚至指定历史版本（PRD 20.4 / Spec 0020）。"""
    target_ver = db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.id == version_id,
            DocumentVersion.document_id == doc.id,
        )
    )
    if target_ver is None:
        raise ValueError("version not found for document")
    doc.current_version_id = target_ver.id
    existing_chunks = db.scalar(
        select(Chunk.id).where(Chunk.document_version_id == target_ver.id).limit(1)
    )
    if existing_chunks is None and target_ver.parsed_content:
        _create_chunks(db, doc, target_ver, target_ver.parsed_content)
    kb = db.get(KnowledgeBase, doc.knowledge_base_id)
    if kb is not None and kb.index_status == "indexed":
        kb.index_status = "stale"
    db.commit()
    _refresh_kb_counts(db, doc.knowledge_base_id)
    return {
        "document_id": doc.id,
        "current_version_id": target_ver.id,
        "version": target_ver.version,
    }
