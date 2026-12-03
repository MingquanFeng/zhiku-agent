"""分块统一接口（M-04，PRD 29.1 DocumentChunker）。"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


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
