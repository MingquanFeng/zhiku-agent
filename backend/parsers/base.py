"""文档解析统一接口（M-03，PRD 29.1 DocumentParser）。

解析器不负责 Agent 决策（PRD 6 架构约束）；
不完整解析结果不得标记为 complete（PRD 6.3）。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class Block:
    """统一文档结构块（PRD 6.2）。"""

    type: str  # heading | paragraph | code
    text: str
    level: int | None = None
    page: int | None = None
    heading_path: tuple[str, ...] = ()
    language: str | None = None  # 代码块语言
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
