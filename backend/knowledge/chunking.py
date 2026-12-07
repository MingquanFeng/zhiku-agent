"""文档清洗与知识分块模块（M-04，PRD 第 7 章 / 29.1 DocumentChunker）。"""

import re
import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

_WS_RUN = re.compile(r"[ \t]+")
_BREAKABLE_LINE = re.compile(r"[^\S\n]*\n[^\S\n]*\n+")


def clean_text(text: str) -> str:
    """规范化空白、统一 Unicode、修复断行。只作用于分块文本，不改原始文件。"""
    text = unicodedata.normalize("NFKC", text)
    text = _WS_RUN.sub(" ", text)
    text = _BREAKABLE_LINE.sub("\n\n", text)
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def estimate_tokens(text: str) -> int:
    """粗略 token 估计（CJK 按字计，其余按 ~4 字符/token）。"""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    rest = len(text) - cjk
    return cjk + max(rest // 4, 1 if rest else 0)


@dataclass
class ChunkData:
    """分块产物（入库前形态）。"""

    content: str
    title_path: list[str] = field(default_factory=list)
    chunk_index: int = 0
    page_start: int | None = None
    page_end: int | None = None
    source_offset: dict | None = None
    token_count: int | None = None
    content_hash: str | None = None
    parent_chunk_index: int | None = None


@dataclass
class ChunkParams:
    """分块配置（PRD 7.4 初始基线，512/64）。"""

    chunk_size: int = 512
    chunk_overlap: int = 64
    min_chunk_size: int = 32


class DocumentChunker(ABC):
    """分块器统一接口：新增策略不改全流程。"""

    name: str = "chunker"

    def __init__(self, params: ChunkParams | None = None) -> None:
        self.params = params or ChunkParams()

    @abstractmethod
    def chunk(self, parsed: dict) -> list[ChunkData]:
        """对 parsed_content（解析器产物）执行分块。"""


class HeadingChunker(DocumentChunker):
    """标题结构分块（PRD 7.3）：按标题边界切块，长章节递归细分并保留父子索引。"""

    name = "heading"

    def chunk(self, parsed: dict) -> list[ChunkData]:
        blocks = parsed.get("blocks", [])
        file_type = parsed.get("parser_name", "")

        if file_type != "markdown" or not any(
            b.get("type") == "heading" for b in blocks
        ):
            return self._chunk_flat(blocks)

        sections = self._split_by_headings(blocks)
        results: list[ChunkData] = []
        for heading_path, section_blocks in sections:
            text = self._render(section_blocks)
            if not text:
                continue
            pages = [b["page"] for b in section_blocks if b.get("page") is not None]
            if estimate_tokens(text) <= self.params.chunk_size:
                results.append(self._make(text, heading_path, pages, results))
            else:
                parent_index = len(results)
                results.append(self._make(text, heading_path, pages, results))
                for piece in self._split_paragraphs(text):
                    results.append(
                        self._make(
                            piece,
                            heading_path,
                            pages,
                            results,
                            parent_chunk_index=parent_index,
                        )
                    )
        return results

    def _split_by_headings(
        self, blocks: list[dict]
    ) -> list[tuple[list[str], list[dict]]]:
        sections: list[tuple[list[str], list[dict]]] = []
        current_path: list[str] = []
        current_blocks: list[dict] = []

        def flush() -> None:
            if current_blocks:
                sections.append((list(current_path), list(current_blocks)))
                current_blocks.clear()

        for block in blocks:
            if block.get("type") == "heading":
                flush()
                current_path = list(block.get("heading_path") or [block["text"]])
            current_blocks.append(block)
        flush()
        return sections

    def _render(self, blocks: list[dict]) -> str:
        parts: list[str] = []
        for block in blocks:
            if block.get("type") == "heading":
                continue
            text = clean_text(block.get("text", ""))
            if text:
                if block.get("type") == "code":
                    lang = block.get("language") or ""
                    prefix = f"```{lang}\n" if lang else "```\n"
                    parts.append(f"{prefix}{text}\n```")
                else:
                    parts.append(text)
        return "\n\n".join(parts)

    def _chunk_flat(self, blocks: list[dict]) -> list[ChunkData]:
        results: list[ChunkData] = []
        for block in blocks:
            text = clean_text(block.get("text", ""))
            if not text:
                continue
            pages = [block["page"]] if block.get("page") is not None else None
            if estimate_tokens(text) <= self.params.chunk_size:
                results.append(self._make(text, [], pages, results))
            else:
                for piece in self._split_paragraphs(text):
                    results.append(self._make(piece, [], pages, results))
        return results

    def _split_paragraphs(self, text: str) -> list[str]:
        paras: list[str] = []
        for seg in text.split("\n\n"):
            seg = clean_text(seg)
            if not seg:
                continue
            if estimate_tokens(seg) > self.params.chunk_size:
                paras.extend(self._hard_split(seg))
            else:
                paras.append(seg)

        pieces: list[str] = []
        buf = ""
        for para in paras:
            candidate = f"{buf}\n\n{para}" if buf else para
            if estimate_tokens(candidate) > self.params.chunk_size and buf:
                if estimate_tokens(buf) >= self.params.min_chunk_size:
                    pieces.append(buf)
                buf = self._tail_overlap(buf) + para if buf else para
            else:
                buf = candidate
        if buf and estimate_tokens(buf) >= self.params.min_chunk_size:
            pieces.append(buf)
        return pieces or ([text] if text else [])

    def _hard_split(self, text: str) -> list[str]:
        sentences = [s for s in re.split(r"(?<=[。！？.!?])", text) if s]
        out: list[str] = []
        buf = ""
        for sent in sentences:
            if estimate_tokens(sent) > self.params.chunk_size:
                if buf:
                    out.append(buf)
                    buf = ""
                out.extend(self._char_window(sent))
                continue
            candidate = buf + sent
            if estimate_tokens(candidate) > self.params.chunk_size and buf:
                out.append(buf)
                buf = self._tail_overlap(buf) + sent
            else:
                buf = candidate
        if buf:
            out.append(buf)
        return out

    def _char_window(self, text: str) -> list[str]:
        size = self.params.chunk_size
        overlap = self.params.chunk_overlap
        step = max(size - overlap, 1)
        return [
            text[i : i + size]
            for i in range(0, len(text), step)
            if text[i : i + size]
        ]

    def _tail_overlap(self, text: str) -> str:
        if self.params.chunk_overlap <= 0:
            return ""
        approx_chars = self.params.chunk_overlap * 2
        tail = text[-approx_chars:]
        cut = tail.find("\n\n")
        return tail[cut + 2 :] if cut >= 0 else tail

    def _make(
        self,
        text: str,
        heading_path: list[str],
        pages: list[int] | None,
        results: list[ChunkData],
        *,
        parent_chunk_index: int | None = None,
    ) -> ChunkData:
        return ChunkData(
            content=text,
            title_path=heading_path,
            chunk_index=len(results),
            page_start=min(pages) if pages else None,
            page_end=max(pages) if pages else None,
            token_count=estimate_tokens(text),
            parent_chunk_index=parent_chunk_index,
        )


DEFAULT_CHUNKER = HeadingChunker()
