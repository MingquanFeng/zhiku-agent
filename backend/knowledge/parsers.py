"""文档解析模块（M-03，PRD 第 6 章 / 29.1 DocumentParser）。

包含：统一接口（Block / ParsedDocument / DocumentParser）、语言检测及
Markdown / TXT / PDF 解析器实现与注册表。
"""

import csv
import re
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

from backend.knowledge.ocr import is_ocr_available, ocr_image_bytes, ocr_pdf_pages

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

        page_texts: dict[int, str] = {}
        empty_pages: list[int] = []
        for page_no, page in enumerate(reader.pages, start=1):
            try:
                page_text = (page.extract_text() or "").strip()
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"page {page_no} extract failed: {exc}")
                page_text = ""

            if not page_text:
                empty_pages.append(page_no)
            else:
                page_texts[page_no] = page_text

        if empty_pages and is_ocr_available():
            tmp_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
                    tf.write(data)
                    tmp_path = Path(tf.name)
                ocr_results = ocr_pdf_pages(tmp_path, empty_pages)
                for pno, text in ocr_results.items():
                    page_texts[pno] = text
                empty_pages = [p for p in empty_pages if p not in ocr_results]
            finally:
                if tmp_path is not None and tmp_path.exists():
                    tmp_path.unlink(missing_ok=True)

        for page_no in range(1, len(reader.pages) + 1):
            text = page_texts.get(page_no, "").strip()
            if not text:
                continue
            for para in text.split("\n\n"):
                para = para.strip()
                if para:
                    blocks.append(Block(type="paragraph", text=para, page=page_no))

        if empty_pages:
            warnings.append(
                f"{len(empty_pages)}/{len(reader.pages)} pages have no extractable text "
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


class DocxParser(DocumentParser):
    """Word (.docx) 解析器（PRD 5.2/6.2）：基于标准库读取正文与标题层级。"""

    name = "docx"
    file_types = (".docx",)
    _NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        warnings: list[str] = []
        blocks: list[Block] = []
        try:
            with zipfile.ZipFile(BytesIO(data)) as zf:
                xml_bytes = zf.read("word/document.xml")
        except Exception as exc:  # noqa: BLE001
            return ParsedDocument(
                title=(file_name or "Word 文档").rsplit(".", 1)[0],
                file_name=file_name,
                file_type="docx",
                blocks=[],
                parse_warnings=[f"docx open failed: {exc}"],
                parser_name=self.name,
                parser_version=self.version,
                quality="failed",
            )

        root = ET.fromstring(xml_bytes)
        body = root.find("./w:body", self._NS)
        headings: list[str] = []
        heading_levels: list[int] = []
        children = list(body) if body is not None else list(root.findall(".//w:body/w:p", self._NS))
        for child in children:
            local_tag = child.tag.rsplit("}", 1)[-1]
            if local_tag == "tbl":
                rows_md: list[str] = []
                for tr in child.findall("./w:tr", self._NS):
                    cells: list[str] = []
                    for tc in tr.findall("./w:tc", self._NS):
                        cell_txt = "".join(t.text for t in tc.findall(".//w:t", self._NS) if t.text).strip()
                        cells.append(re.sub(r"\s+", " ", cell_txt).replace("|", "\\|"))
                    if any(cells):
                        rows_md.append("| " + " | ".join(cells) + " |")
                if rows_md:
                    col_cnt = rows_md[0].count("|") - 1
                    sep = "| " + " | ".join(["---"] * max(1, col_cnt)) + " |"
                    tbl_text = "\n".join([rows_md[0], sep, *rows_md[1:]])
                    blocks.append(
                        Block(
                            type="paragraph",
                            text=tbl_text,
                            heading_path=tuple(headings),
                            metadata={"is_table": True},
                        )
                    )
                continue
            if local_tag != "p":
                continue
            p = child
            texts = [t.text for t in p.findall(".//w:t", self._NS) if t.text]
            para_text = "".join(texts).strip()
            if not para_text:
                continue
            pstyle = p.find("./w:pPr/w:pStyle", self._NS)
            style_val = (
                pstyle.attrib.get(f"{{{self._NS['w']}}}val", "")
                if pstyle is not None
                else ""
            )
            m = re.match(r"(?:Heading|heading)\s*([1-6])", style_val)
            if m:
                level = int(m.group(1))
                while heading_levels and heading_levels[-1] >= level:
                    heading_levels.pop()
                    headings.pop()
                headings.append(para_text)
                heading_levels.append(level)
                blocks.append(
                    Block(
                        type="heading",
                        text=para_text,
                        level=level,
                        heading_path=tuple(headings),
                    )
                )
            else:
                blocks.append(
                    Block(
                        type="paragraph",
                        text=para_text,
                        heading_path=tuple(headings),
                    )
                )

        title = (
            next((b.text for b in blocks if b.type == "heading"), None)
            or (file_name or "Word 文档").rsplit(".", 1)[0]
        )
        full_text = "\n".join(b.text for b in blocks)
        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type="docx",
            language=detect_language(full_text),
            blocks=blocks,
            parse_warnings=warnings,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete" if blocks else "partial",
        )


class _SimpleXhtmlExtractor(HTMLParser):
    """标准库轻量 XHTML 文本与标题提取器（供 EPUB 解析复用）。"""

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._heading_level: int | None = None
        self._buf: list[str] = []
        self.items: list[tuple[str, str, int | None]] = []  # (type, text, level)

    def _flush(self, kind: str, level: int | None = None) -> None:
        text = re.sub(r"\s+", " ", "".join(self._buf)).strip()
        self._buf.clear()
        if text:
            self.items.append((kind, text, level))

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        t = tag.lower()
        if t in {"script", "style", "head", "title"}:
            self._skip_depth += 1
        elif self._skip_depth == 0:
            if t in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                self._flush("paragraph")
                self._heading_level = int(t[1])
            elif t in {"p", "div", "li", "blockquote", "section"}:
                self._flush("paragraph")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "head", "title"} and self._skip_depth > 0:
            self._skip_depth -= 1
        elif self._skip_depth == 0:
            if t in {"h1", "h2", "h3", "h4", "h5", "h6"} and self._heading_level is not None:
                self._flush("heading", self._heading_level)
                self._heading_level = None
            elif t in {"p", "div", "li", "blockquote", "section"}:
                self._flush("paragraph")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._buf.append(data)

    def finish(self) -> list[tuple[str, str, int | None]]:
        self._flush("heading" if self._heading_level else "paragraph", self._heading_level)
        return self.items


class EpubParser(DocumentParser):
    """EPUB 电子书解析器（Spec 0019）：基于标准库按阅读顺序提取章节与段落。"""

    name = "epub"
    file_types = (".epub",)

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        warnings: list[str] = []
        blocks: list[Block] = []
        meta_title: str | None = None
        meta_author: str | None = None
        try:
            with zipfile.ZipFile(BytesIO(data)) as zf:
                names = set(zf.namelist())
                html_entries: list[str] = []
                # 尝试按 container.xml -> OPF spine 读取标准章节顺序
                if "META-INF/container.xml" in names:
                    try:
                        c_root = ET.fromstring(zf.read("META-INF/container.xml"))
                        rf = c_root.find(".//{*}rootfile")
                        opf_path = rf.attrib.get("full-path") if rf is not None else None
                        if opf_path and opf_path in names:
                            opf_root = ET.fromstring(zf.read(opf_path))
                            t_el = opf_root.find(".//{*}title")
                            if t_el is not None and t_el.text:
                                meta_title = t_el.text.strip()
                            a_el = opf_root.find(".//{*}creator")
                            if a_el is not None and a_el.text:
                                meta_author = a_el.text.strip()
                            opf_dir = str(Path(opf_path).parent)
                            manifest = {
                                el.attrib.get("id", ""): el.attrib.get("href", "")
                                for el in opf_root.findall(".//{*}manifest/{*}item")
                            }
                            for itemref in opf_root.findall(".//{*}spine/{*}itemref"):
                                href = manifest.get(itemref.attrib.get("idref", ""), "")
                                if not href:
                                    continue
                                full = href if opf_dir in ("", ".") else f"{opf_dir}/{href}"
                                if full in names:
                                    html_entries.append(full)
                    except Exception as exc:  # noqa: BLE001
                        warnings.append(f"epub spine fallback: {exc}")

                if not html_entries:
                    html_entries = sorted(
                        n for n in names if n.lower().endswith((".xhtml", ".html", ".htm"))
                    )

                headings: list[str] = []
                heading_levels: list[int] = []
                for idx, entry in enumerate(html_entries, start=1):
                    raw_html = zf.read(entry).decode("utf-8", errors="replace")
                    ext = _SimpleXhtmlExtractor()
                    ext.feed(raw_html)
                    for kind, text, level in ext.finish():
                        if kind == "heading" and level is not None:
                            while heading_levels and heading_levels[-1] >= level:
                                heading_levels.pop()
                                headings.pop()
                            headings.append(text)
                            heading_levels.append(level)
                            blocks.append(
                                Block(
                                    type="heading",
                                    text=text,
                                    level=level,
                                    page=idx,
                                    heading_path=tuple(headings),
                                )
                            )
                        else:
                            blocks.append(
                                Block(
                                    type="paragraph",
                                    text=text,
                                    page=idx,
                                    heading_path=tuple(headings),
                                )
                            )
        except Exception as exc:  # noqa: BLE001
            return ParsedDocument(
                title=(file_name or "EPUB 电子书").rsplit(".", 1)[0],
                file_name=file_name,
                file_type="epub",
                blocks=[],
                parse_warnings=[f"epub open failed: {exc}"],
                parser_name=self.name,
                parser_version=self.version,
                quality="failed",
            )

        title = meta_title or (file_name or "EPUB 电子书").rsplit(".", 1)[0]
        full_text = "\n".join(b.text for b in blocks)
        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type="epub",
            author=meta_author,
            language=detect_language(full_text),
            blocks=blocks,
            parse_warnings=warnings,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete" if blocks else "partial",
        )


class PptxParser(DocumentParser):
    """PowerPoint (.pptx) 解析器（Spec 0019）：按幻灯片页码提取每页文本。"""

    name = "pptx"
    file_types = (".pptx",)
    _SLIDE_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        blocks: list[Block] = []
        warnings: list[str] = []
        try:
            with zipfile.ZipFile(BytesIO(data)) as zf:
                slide_entries: list[tuple[int, str]] = []
                for name in zf.namelist():
                    m = self._SLIDE_RE.match(name)
                    if m:
                        slide_entries.append((int(m.group(1)), name))
                slide_entries.sort(key=lambda pair: pair[0])

                for slide_no, entry in slide_entries:
                    root = ET.fromstring(zf.read(entry))
                    # 按段落 <a:p> 汇总文本，保持幻灯片条目清晰
                    lines: list[str] = []
                    for p in root.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}p"):
                        t_parts = [
                            t.text
                            for t in p.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}t")
                            if t.text
                        ]
                        line = "".join(t_parts).strip()
                        if line:
                            lines.append(line)
                    if not lines:
                        continue
                    slide_heading = f"第 {slide_no} 页：{lines[0][:60]}"
                    blocks.append(
                        Block(
                            type="heading",
                            text=slide_heading,
                            level=1,
                            page=slide_no,
                            heading_path=(slide_heading,),
                        )
                    )
                    if len(lines) > 1:
                        blocks.append(
                            Block(
                                type="paragraph",
                                text="\n".join(lines[1:]),
                                page=slide_no,
                                heading_path=(slide_heading,),
                            )
                        )
        except Exception as exc:  # noqa: BLE001
            return ParsedDocument(
                title=(file_name or "演示文稿").rsplit(".", 1)[0],
                file_name=file_name,
                file_type="pptx",
                blocks=[],
                parse_warnings=[f"pptx open failed: {exc}"],
                parser_name=self.name,
                parser_version=self.version,
                quality="failed",
            )

        title = (file_name or "演示文稿").rsplit(".", 1)[0]
        full_text = "\n".join(b.text for b in blocks)
        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type="pptx",
            language=detect_language(full_text),
            blocks=blocks,
            parse_warnings=warnings,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete" if blocks else "partial",
        )


class CodeParser(DocumentParser):
    """源代码文件解析器（PRD 5.2 / Spec 0019）：提取顶层定义并保留完整代码段。"""

    name = "code"
    file_types = (
        ".py", ".ts", ".tsx", ".js", ".jsx", ".vue", ".css",
        ".rs", ".go", ".java", ".c", ".cpp", ".h",
        ".sql", ".sh", ".json", ".yaml", ".yml", ".toml",
    )
    _SYMBOL_RE = re.compile(
        r"^(?:def|class|async\s+def|function|export\s+(?:async\s+)?function|pub\s+fn|fn|func|struct)\s+([A-Za-z0-9_]+)",
        re.MULTILINE,
    )

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        raw_text = data.decode("utf-8", errors="replace")
        lines = raw_text.splitlines()
        text = raw_text.strip()
        ext = Path(file_name or "code.txt").suffix.lstrip(".") or "code"
        blocks: list[Block] = []
        base_heading = file_name or "code"

        sym_spans: list[tuple[int, str]] = []
        for idx, ln in enumerate(lines, start=1):
            m = self._SYMBOL_RE.match(ln)
            if m:
                sym_spans.append((idx, m.group(1)))

        if len(sym_spans) >= 2:
            if sym_spans[0][0] > 1:
                preamble = "\n".join(lines[: sym_spans[0][0] - 1]).strip()
                if preamble:
                    blocks.append(
                        Block(
                            type="code",
                            text=preamble,
                            language=ext,
                            heading_path=(base_heading, "模块头部与导入"),
                            metadata={"line_start": 1, "line_end": sym_spans[0][0] - 1},
                        )
                    )
            for i, (start_ln, sym_name) in enumerate(sym_spans):
                end_ln = sym_spans[i + 1][0] - 1 if i + 1 < len(sym_spans) else len(lines)
                seg = "\n".join(lines[start_ln - 1 : end_ln]).strip()
                if not seg:
                    continue
                blocks.append(
                    Block(
                        type="heading",
                        text=sym_name,
                        level=2,
                        heading_path=(base_heading, sym_name),
                        metadata={"line_start": start_ln, "line_end": end_ln},
                    )
                )
                blocks.append(
                    Block(
                        type="code",
                        text=seg,
                        language=ext,
                        heading_path=(base_heading, sym_name),
                        metadata={"line_start": start_ln, "line_end": end_ln},
                    )
                )
        else:
            symbols = [s for _, s in sym_spans]
            if symbols:
                blocks.append(
                    Block(
                        type="heading",
                        text=f"符号列表: {', '.join(symbols[:12])}",
                        level=1,
                        heading_path=(base_heading,),
                    )
                )
            if text:
                blocks.append(
                    Block(
                        type="code",
                        text=text,
                        language=ext,
                        heading_path=(base_heading,),
                        metadata={"line_start": 1, "line_end": max(1, len(lines))},
                    )
                )
        return ParsedDocument(
            title=file_name or "代码文件",
            file_name=file_name,
            file_type=ext,
            language="en",
            blocks=blocks,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete" if blocks else "partial",
        )


class HtmlParser(DocumentParser):
    """本地 HTML 网页文档解析器（Spec 0020）：过滤导航/脚本噪声并保留章节标题树。"""

    name = "html"
    file_types = (".html", ".htm")

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        raw_html = data.decode("utf-8", errors="replace")
        title_match = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
        doc_title = (
            re.sub(r"\s+", " ", title_match.group(1)).strip()
            if title_match and title_match.group(1).strip()
            else (file_name or "HTML 文档").rsplit(".", 1)[0]
        )
        # 剔除 nav / footer / aside 常见页面框架噪声
        cleaned_html = re.sub(
            r"<(nav|footer|aside)\b[^>]*>.*?</\1>",
            " ",
            raw_html,
            flags=re.IGNORECASE | re.DOTALL,
        )
        ext = _SimpleXhtmlExtractor()
        ext.feed(cleaned_html)
        blocks: list[Block] = []
        headings: list[str] = []
        levels: list[int] = []
        for kind, text, level in ext.finish():
            if kind == "heading" and level is not None:
                while levels and levels[-1] >= level:
                    levels.pop()
                    headings.pop()
                headings.append(text)
                levels.append(level)
                blocks.append(Block(type="heading", text=text, level=level, heading_path=tuple(headings)))
            else:
                blocks.append(Block(type="paragraph", text=text, heading_path=tuple(headings)))
        full_text = "\n".join(b.text for b in blocks)
        return ParsedDocument(
            title=doc_title,
            file_name=file_name,
            file_type="html",
            language=detect_language(full_text),
            blocks=blocks,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete" if blocks else "partial",
        )


def _rows_to_markdown_table_blocks(
    rows: list[list[str]], sheet_title: str, rows_per_block: int = 35
) -> list[Block]:
    non_empty = [r for r in rows if any(c.strip() for c in r)]
    if not non_empty:
        return []
    col_cnt = max(len(r) for r in non_empty)
    norm = [[(r[i].strip().replace("|", "\\|") if i < len(r) else "") for i in range(col_cnt)] for r in non_empty]
    header = norm[0]
    body = norm[1:] or [norm[0]]
    sep = ["---"] * col_cnt
    blocks: list[Block] = [
        Block(type="heading", text=sheet_title, level=1, heading_path=(sheet_title,))
    ]
    for start in range(0, len(body), rows_per_block):
        part = body[start : start + rows_per_block]
        md_lines = [
            "| " + " | ".join(header) + " |",
            "| " + " | ".join(sep) + " |",
            *("| " + " | ".join(r) + " |" for r in part),
        ]
        blocks.append(
            Block(
                type="paragraph",
                text="\n".join(md_lines),
                heading_path=(sheet_title,),
                metadata={"is_table": True, "row_start": start + 1, "row_end": start + len(part)},
            )
        )
    return blocks


class CsvParser(DocumentParser):
    """CSV / TSV 结构化表格解析器（Spec 0020）：保留表头分块以便统计与精确问答。"""

    name = "csv"
    file_types = (".csv", ".tsv")

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        text = data.decode("utf-8-sig", errors="replace")
        delim = "\t" if (file_name or "").lower().endswith(".tsv") else ","
        reader = csv.reader(text.splitlines(), delimiter=delim)
        rows = [list(r) for r in reader]
        title = (file_name or "数据表").rsplit(".", 1)[0]
        blocks = _rows_to_markdown_table_blocks(rows, title)
        full_text = "\n".join(b.text for b in blocks)
        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type="csv",
            language=detect_language(full_text),
            blocks=blocks,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete" if blocks else "partial",
        )


class XlsxParser(DocumentParser):
    """Excel (.xlsx) 工作簿解析器（Spec 0020）：零第三方依赖解析多 Sheet 结构化表格。"""

    name = "xlsx"
    file_types = (".xlsx",)

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        blocks: list[Block] = []
        warnings: list[str] = []
        title = (file_name or "Excel 表格").rsplit(".", 1)[0]
        try:
            with zipfile.ZipFile(BytesIO(data)) as zf:
                names = set(zf.namelist())
                shared: list[str] = []
                if "xl/sharedStrings.xml" in names:
                    ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                    for si in ss_root.findall(".//{*}si"):
                        shared.append("".join(t.text for t in si.findall(".//{*}t") if t.text))

                sheet_names: list[str] = []
                if "xl/workbook.xml" in names:
                    wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
                    for sh in wb_root.findall(".//{*}sheets/{*}sheet"):
                        sheet_names.append(sh.attrib.get("name") or "Sheet")

                sheet_files = sorted(
                    n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n)
                )
                for idx, sf in enumerate(sheet_files):
                    s_title = sheet_names[idx] if idx < len(sheet_names) else f"Sheet{idx + 1}"
                    s_root = ET.fromstring(zf.read(sf))
                    rows: list[list[str]] = []
                    for row_el in s_root.findall(".//{*}sheetData/{*}row"):
                        row_vals: list[str] = []
                        for c_el in row_el.findall("./{*}c"):
                            c_type = c_el.attrib.get("t", "")
                            v_el = c_el.find("./{*}v")
                            is_el = c_el.find("./{*}is")
                            val = ""
                            if c_type == "s" and v_el is not None and v_el.text:
                                s_idx = int(v_el.text)
                                val = shared[s_idx] if 0 <= s_idx < len(shared) else v_el.text
                            elif c_type == "inlineStr" and is_el is not None:
                                val = "".join(t.text for t in is_el.findall(".//{*}t") if t.text)
                            elif v_el is not None and v_el.text:
                                val = v_el.text
                            row_vals.append(val)
                        if any(v.strip() for v in row_vals):
                            rows.append(row_vals)
                    blocks.extend(_rows_to_markdown_table_blocks(rows, s_title))
        except Exception as exc:  # noqa: BLE001
            return ParsedDocument(
                title=title,
                file_name=file_name,
                file_type="xlsx",
                blocks=[],
                parse_warnings=[f"xlsx open failed: {exc}"],
                parser_name=self.name,
                parser_version=self.version,
                quality="failed",
            )
        full_text = "\n".join(b.text for b in blocks)
        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type="xlsx",
            language=detect_language(full_text),
            blocks=blocks,
            parse_warnings=warnings,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete" if blocks else "partial",
        )


class ImageOcrParser(DocumentParser):
    """独立图片 OCR 解析器（Spec 0020）：基于 macOS Apple Vision 提取截图/扫描图文字。"""

    name = "image_ocr"
    file_types = (".png", ".jpg", ".jpeg", ".webp")

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        title = (file_name or "图片资料").rsplit(".", 1)[0]
        ext = Path(file_name or "img.png").suffix.lower() or ".png"
        text = ocr_image_bytes(data, suffix=ext)
        warnings: list[str] = []
        blocks: list[Block] = []
        if text:
            for para in text.split("\n\n"):
                if para.strip():
                    blocks.append(Block(type="paragraph", text=para.strip(), page=1, heading_path=(title,)))
        else:
            warnings.append("no OCR text extracted from image (or OCR unavailable in current environment)")
            blocks.append(Block(type="paragraph", text=f"[图片归档：{title}]", page=1, heading_path=(title,)))
        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type="image",
            language=detect_language(text),
            blocks=blocks,
            parse_warnings=warnings,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete" if text else "partial",
        )


class MediaTranscriptParser(DocumentParser):
    """字幕与音视频转录文本解析器（Spec 0020）：支持 .srt / .vtt 时间轴分段与音视频元数据归档。"""

    name = "transcript"
    file_types = (".srt", ".vtt", ".mp3", ".m4a", ".wav", ".mp4")
    _TS_LINE_RE = re.compile(r"(\d{1,2}:\d{2}:\d{2}[.,]\d+|\d{1,2}:\d{2}[.,]\d+)\s*-->\s*(\S+)")

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        title = (file_name or "音视频资料").rsplit(".", 1)[0]
        ext = Path(file_name or "audio.srt").suffix.lower()
        blocks: list[Block] = []
        warnings: list[str] = []
        if ext in {".srt", ".vtt"}:
            text = data.decode("utf-8-sig", errors="replace")
            cur_ts = ""
            buf: list[str] = []
            for raw_ln in text.splitlines():
                ln = raw_ln.strip()
                if not ln or ln == "WEBVTT" or ln.isdigit():
                    continue
                m = self._TS_LINE_RE.search(ln)
                if m:
                    if buf:
                        h = f"{title} [{cur_ts}]" if cur_ts else title
                        blocks.append(Block(type="paragraph", text=" ".join(buf), heading_path=(h,)))
                        buf.clear()
                    cur_ts = m.group(1).split(",")[0].split(".")[0]
                else:
                    buf.append(re.sub(r"<[^>]+>", "", ln))
            if buf:
                h = f"{title} [{cur_ts}]" if cur_ts else title
                blocks.append(Block(type="paragraph", text=" ".join(buf), heading_path=(h,)))
        else:
            warnings.append("binary media indexed with metadata; import companion .srt/.vtt for full timestamps")
            size_kb = round(len(data) / 1024, 1)
            blocks.append(
                Block(
                    type="paragraph",
                    text=f"音视频媒体归档：《{title}》（格式 {ext}，大小 {size_kb} KB）。可搭配同名 .srt/.vtt 字幕或转录文本执行逐句检索。",
                    heading_path=(title,),
                )
            )
        full_text = "\n".join(b.text for b in blocks)
        return ParsedDocument(
            title=title,
            file_name=file_name,
            file_type=ext.lstrip("."),
            language=detect_language(full_text),
            blocks=blocks,
            parse_warnings=warnings,
            parser_name=self.name,
            parser_version=self.version,
            quality="complete" if ext in {".srt", ".vtt"} and blocks else "partial",
        )


_PARSERS: list[DocumentParser] = [
    MarkdownParser(),
    TxtParser(),
    PdfParser(),
    DocxParser(),
    EpubParser(),
    PptxParser(),
    HtmlParser(),
    CsvParser(),
    XlsxParser(),
    ImageOcrParser(),
    MediaTranscriptParser(),
    CodeParser(),
]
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
