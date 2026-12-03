"""标题结构分块（M-04，PRD 7.3）。

适用于 Markdown 与技术文档：以标题为边界组装片段；
单个标题下内容超出 chunk_size 时按段落递归细分（策略组合）。
"""

from backend.chunking.base import ChunkData, DocumentChunker
from backend.chunking.cleaning import clean_text, estimate_tokens
from backend.parsers.base import ParsedDocument  # noqa: F401 仅类型参考


class HeadingChunker(DocumentChunker):
    name = "heading"

    def chunk(self, parsed: dict) -> list[ChunkData]:
        blocks = parsed.get("blocks", [])
        file_type = parsed.get("parser_name", "")

        # 无标题结构的文档退化为按段落聚合并递归细分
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
                # 长章节递归细分（父子关系：标题章节 → 子片段）
                parent_index = len(results)
                results.append(
                    self._make(text, heading_path, pages, results, is_parent=True)
                )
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

    # --- 组装 ---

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
        """段落级递归细分，保序、允许合并小段、带 overlap。

        单个超长段落按句子/字符硬切分，保证不超 chunk_size。
        """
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
        """单段落硬切分：先按句子边界，仍超长则按字符窗口。"""
        import re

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
        """按 chunk_size 对应字符数切窗，带 overlap。"""
        size = self.params.chunk_size  # 中文 1 字 ≈ 1 token
        overlap = self.params.chunk_overlap
        step = max(size - overlap, 1)
        return [text[i : i + size] for i in range(0, len(text), step) if text[i : i + size]]

    def _tail_overlap(self, text: str) -> str:
        """取尾部约 overlap tokens 的文本作为下一段开头。"""
        if self.params.chunk_overlap <= 0:
            return ""
        approx_chars = self.params.chunk_overlap * 2  # 中文 1:1、英文 4:1 的折中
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
        is_parent: bool = False,
        parent_chunk_index: int | None = None,
    ) -> ChunkData:
        page_start = min(pages) if pages else None
        page_end = max(pages) if pages else None
        return ChunkData(
            content=text,
            title_path=heading_path,
            chunk_index=len(results),
            page_start=page_start,
            page_end=page_end,
            token_count=estimate_tokens(text),
            parent_chunk_index=parent_chunk_index,
        )
