"""PDF 解析器（M-03，PRD 6.3）。

支持：普通文本 PDF、多页、页码定位。
无法提取的页记录解析警告（可能是扫描版），不标记为 complete（PRD 6.3）。
"""

from io import BytesIO

from pypdf import PdfReader

from backend.parsers.base import Block, DocumentParser, ParsedDocument
from backend.parsers.lang import detect_language


class PdfParser(DocumentParser):
    name = "pdf"
    file_types = (".pdf",)

    def parse(self, data: bytes, file_name: str | None) -> ParsedDocument:
        warnings: list[str] = []
        blocks: list[Block] = []

        try:
            reader = PdfReader(BytesIO(data))
        except Exception as exc:  # noqa: BLE001 损坏文件也要给出失败原因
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
        except Exception:  # noqa: BLE001 元数据损坏不影响正文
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
