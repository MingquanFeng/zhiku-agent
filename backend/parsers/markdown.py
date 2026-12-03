"""Markdown 解析器（M-03，PRD 6.4）。

保留：多级标题、标题所属章节、段落、列表（作段落）、代码块、YAML Front Matter。
"""

from backend.parsers.base import Block, DocumentParser, ParsedDocument
from backend.parsers.lang import detect_language

_HEADING_PREFIXES = ("#", "##", "###", "####", "#####", "######")


class MarkdownParser(DocumentParser):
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
        headings: list[str] = []  # (level, text) 扁平栈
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
                # 标题栈回退到当前层级
                while heading_levels and heading_levels[-1] >= level:
                    heading_levels.pop()
                    headings.pop()
                heading_levels.append(level)
                headings.append(title_text)
                blocks.append(
                    Block(type="heading", text=title_text, level=level, heading_path=tuple(headings))
                )
                continue

            if not stripped:
                flush_para()
                continue

            para_buf.append(line)

        if code_lang is not None:  # 未闭合代码块
            flush_para()
            blocks.append(Block(type="code", text="\n".join(code_buf), heading_path=tuple(headings)))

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
