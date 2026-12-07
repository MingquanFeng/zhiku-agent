"""文档解析模块（M-03，PRD 第 6 章 / 29.1 DocumentParser）。

包含：统一接口（Block / ParsedDocument / DocumentParser）、语言检测及
Markdown / TXT / PDF 解析器实现与注册表。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

_HEADING_PREFIXES = ("#", "##", "###", "####", "#####", "######")


def detect_language(text: str) -> str:
    """按 CJK 字符占比粗略判断语言（zh / en）。"""
    if not text:
        return "en"
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return "zh" if cjk / max(len(text), 1) > 0.1 else "en"


@dataclass
class Block:
    """统一文档结构块（PRD 6.2）。"""

    type: str  # heading | paragraph | code
    text: str
    level: int | None = None
    page: int | None = None
    heading_path: tuple[str, ...] = ()
    language: str | None = None
    metadata: dict | None = None


@dataclass
class ParsedDocument:
    """统一解析结果（PRD 6.2）。"""

    title: str
    file_name: str | None = None
    file_type: str = ""
    author: str | None = None
    language: str | None = None
    front_matter: str | None = None
    blocks: list[Block] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)
    parser_name: str = ""
    parser_version: str = "1"
    quality: str = "complete"  # complete | partial | failed

    def to_dict(self) -> dict:
        return {
            "blocks": [
                {
                    "type": b.type,
                    "text": b.text,
                    "level": b.level,
                    "page": b.page,
                    "heading_path": list(b.heading_path),
                    "language": b.language,
                    "metadata": b.metadata,
                }
                for b in self.blocks
            ],
            "front_matter": self.front_matter,
            "parse_warnings": self.parse_warnings,
            "quality": self.quality,
            "parser_name": self.parser_name,
            "parser_version": self.parser_version,
            "author": self.author,
            "language": self.language,
        }


class DocumentParser(ABC):
    """解析器统一接口：新增格式不改全流程（PRD 6 架构约束）。"""

    name: str = "parser"
    version: str = "1"
    file_types: tuple[str, ...] = ()

    @abstractmethod
    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        """解析原始字节流，返回统一文档结构。"""


class MarkdownParser(DocumentParser):
    """Markdown 解析器（PRD 6.4）：保留多级标题栈、代码块与 Front Matter。"""

    name = "markdown"
    file_types = (".md", ".markdown")

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        text = data.decode("utf-8", errors="replace")
        lines = text.splitlines()

        front_matter: str | None = None
        if lines and lines[0].strip() == "---":
            for i, line in enumerate(lines[1:], start=1):
                if line.strip() in ("---", "..."):
                    front_matter = "\n".join(lines[1:i])
                    lines = lines[i + 1 :]
                    break

        blocks: list[Block] = []
        headings: list[str] = []
        heading_levels: list[int] = []
        para_buf: list[str] = []
        code_lang: str | None = None
        code_buf: list[str] = []

        def flush_para() -> None:
            if para_buf:
                blocks.append(
                    Block(
                        type="paragraph",
                        text="\n".join(para_buf).strip(),
                        heading_path=tuple(headings),
                    )
                )
                para_buf.clear()

        for line in lines:
            stripped = line.strip()
            if code_lang is not None:
                if stripped.startswith("```"):
                    blocks.append(
                        Block(
                            type="code",
                            text="\n".join(code_buf),
                            heading_path=tuple(headings),
                            language=code_lang,
                        )
                    )
                    code_buf.clear()
                    code_lang = None
                else:
                    code_buf.append(line)
                continue

            if stripped.startswith("```"):
                flush_para()
                code_lang = stripped[3:].strip() or "text"
                continue

            if stripped.startswith(_HEADING_PREFIXES) and stripped.lstrip("#").startswith(
                (" ", "")
            ):
                flush_para()
                level = len(stripped) - len(stripped.lstrip("#"))
                title_text = stripped.lstrip("#").strip()
                while heading_levels and heading_levels[-1] >= level:
                    heading_levels.pop()
                    headings.pop()
                heading_levels.append(level)
                headings.append(title_text)
                blocks.append(
                    Block(
                        type="heading",
                        text=title_text,
                        level=level,
                        heading_path=tuple(headings),
                    )
                )
                continue

            if not stripped:
                flush_para()
                continue

            para_buf.append(line)

        if code_lang is not None:
            flush_para()
            blocks.append(
                Block(type="code", text="\n".join(code_buf), heading_path=tuple(headings))
            )

        flush_para()

        title = (file_name or "未命名文档").rsplit(".", 1)[0]
        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type="markdown",
            language=detect_language(text),
            front_matter=front_matter,
            blocks=blocks,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete",
        )


class TxtParser(DocumentParser):
    """纯文本解析器。"""

    name = "txt"
    file_types = (".txt",)

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            text = data.decode("utf-8", errors="replace")
            warnings = [f"decode fallback with replacement: {exc}"]
            quality = "partial"
        else:
            warnings, quality = [], "complete"

        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        title = (file_name or "未命名文本").rsplit(".", 1)[0]
        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type="txt",
            language=detect_language(text),
            blocks=[Block(type="paragraph", text=p) for p in paragraphs],
            parse_warnings=warnings,
            parser_name=self.name,
            parser_version=self.version,
            quality=quality,
        )


class PdfParser(DocumentParser):
    """PDF 解析器（PRD 6.3）：支持多页与页码定位，扫描页不标记 complete。"""

    name = "pdf"
    file_types = (".pdf",)

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        warnings: list[str] = []
        blocks: list[Block] = []

        try:
            reader = PdfReader(BytesIO(data))
        except Exception as exc:  # noqa: BLE001
            return ParsedDocument(
                title=(file_name or "PDF 文档").rsplit(".", 1)[0],
                file_name=file_name,
                file_type="pdf",
                blocks=[],
                parse_warnings=[f"cannot open pdf: {exc}"],
                parser_name=self.name,
                parser_version=self.version,
                quality="failed",
            )

        meta_title = None
        try:
            meta_title = (reader.metadata or {}).get("/Title") or None
        except Exception:  # noqa: BLE001
            warnings.append("metadata unreadable")

        empty_pages = 0
        for page_no, page in enumerate(reader.pages, start=1):
            try:
                page_text = (page.extract_text() or "").strip()
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"page {page_no} extract failed: {exc}")
                page_text = ""

            if not page_text:
                empty_pages += 1
                continue
            for para in page_text.split("\n\n"):
                para = para.strip()
                if para:
                    blocks.append(Block(type="paragraph", text=para, page=page_no))

        if empty_pages:
            warnings.append(
                f"{empty_pages}/{len(reader.pages)} pages have no extractable text "
                "(possibly scanned or image-only)"
            )

        quality = "complete" if not warnings and blocks else "partial"
        title = str(meta_title) if meta_title else (file_name or "PDF 文档").rsplit(".", 1)[0]
        full_text = "\n".join(b.text for b in blocks)

        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type="pdf",
            language=detect_language(full_text),
            blocks=blocks,
            parse_warnings=warnings,
            parser_name=self.name,
            parser_version=self.version,
            quality=quality,
        )


_PARSERS: list[DocumentParser] = [MarkdownParser(), TxtParser(), PdfParser()]
_BY_TYPE: dict[str, DocumentParser] = {
    ext: parser for parser in _PARSERS for ext in parser.file_types
}

SUPPORTED_EXTENSIONS = frozenset(_BY_TYPE)


def get_parser(file_name_or_ext: str) -> DocumentParser:
    """按扩展名获取解析器；未注册类型抛 ValueError。"""
    ext = Path(file_name_or_ext).suffix.lower()
    parser = _BY_TYPE.get(ext)
    if parser is None:
        raise ValueError(f"unsupported file type: {ext or '(none)'}")
    return parser
