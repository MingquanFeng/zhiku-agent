"""上下文工程（M-10，PRD 第 15 章）：去重、预算控制与可引用编号。"""

from dataclasses import dataclass

from backend.knowledge.retrieval import RetrievalHit


def estimate_tokens(text: str) -> int:
    """保守估算中英文混合文本 Token 数（不引入额外 tokenizer 依赖）。"""
    if not text:
        return 0
    return max(1, len(text) // 2)


@dataclass
class ContextItem:
    index: int
    hit: RetrievalHit
    estimated_tokens: int


@dataclass
class BuiltContext:
    text: str
    items: list[ContextItem]
    used_tokens: int
    dropped_count: int


def build_knowledge_context(
    hits: list[RetrievalHit],
    *,
    token_budget: int = 6000,
) -> BuiltContext:
    """按 chunk_id 去重并按 Token 预算裁剪，输出带 [N] 编号的证据上下文。"""
    seen_chunks: set[int] = set()
    items: list[ContextItem] = []
    used_tokens = 0
    dropped = 0
    lines: list[str] = []

    for hit in hits:
        if hit.chunk_id in seen_chunks:
            continue
        seen_chunks.add(hit.chunk_id)

        title = " / ".join(hit.title_path or []) or hit.metadata.get("file_name") or f"文档#{hit.document_id}"
        loc = _format_location(hit.source_location)
        header = f"[{len(items) + 1}] {title}{loc}"
        block = f"{header}\n{hit.content.strip()}"
        cost = estimate_tokens(block)

        if items and used_tokens + cost > token_budget:
            dropped += 1
            continue

        idx = len(items) + 1
        items.append(ContextItem(index=idx, hit=hit, estimated_tokens=cost))
        lines.append(block)
        used_tokens += cost

    return BuiltContext(
        text="\n\n".join(lines),
        items=items,
        used_tokens=used_tokens,
        dropped_count=dropped,
    )


def _format_location(loc: dict | None) -> str:
    if not loc:
        return ""
    page_start = loc.get("page_start")
    if page_start is not None:
        page_end = loc.get("page_end")
        if page_end and page_end != page_start:
            return f" (P.{page_start}-{page_end})"
        return f" (P.{page_start})"
    return ""
