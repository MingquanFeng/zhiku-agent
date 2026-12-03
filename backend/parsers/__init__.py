"""zhiku-agent 文档解析（M-03）。"""

from pathlib import Path

from backend.parsers.base import DocumentParser, ParsedDocument
from backend.parsers.markdown import MarkdownParser
from backend.parsers.pdf import PdfParser
from backend.parsers.txt import TxtParser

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


__all__ = [
    "DocumentParser",
    "ParsedDocument",
    "get_parser",
    "SUPPORTED_EXTENSIONS",
    "MarkdownParser",
    "TxtParser",
    "PdfParser",
]
