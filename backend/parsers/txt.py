"""纯文本解析器（M-03）。"""

from backend.parsers.base import Block, DocumentParser, ParsedDocument
from backend.parsers.lang import detect_language


class TxtParser(DocumentParser):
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
