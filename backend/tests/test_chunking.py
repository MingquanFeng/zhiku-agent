"""分块模块测试（M-04）。"""

from backend.knowledge.chunking import ChunkParams, HeadingChunker


def _parse_markdown(content: str) -> dict:
    from backend.knowledge.parsers import MarkdownParser

    return MarkdownParser().parse(content.encode("utf-8"), "doc.md").to_dict()


def test_heading_sections():
    parsed = _parse_markdown(
        "# 标题一\n\n段落 A。\n\n## 子标题\n\n段落 B。\n\n# 标题二\n\n段落 C。"
    )
    chunks = HeadingChunker().chunk(parsed)
    assert [c.title_path for c in chunks] == [
        ["标题一"],
        ["标题一", "子标题"],
        ["标题二"],
    ]
    assert "段落 A" in chunks[0].content
    assert chunks[1].content == "段落 B。"
    assert "段落 C" in chunks[2].content
    assert [c.chunk_index for c in chunks] == [0, 1, 2]


def test_code_block_kept_in_chunk():
    parsed = _parse_markdown("# 代码\n\n说明文字。\n\n```python\nprint(1)\n```")
    chunks = HeadingChunker().chunk(parsed)
    assert "```python" in chunks[0].content
    assert "print(1)" in chunks[0].content


def test_long_section_split_with_parent():
    para = "这是一段用于测试长章节切分的中文内容。" * 30  # 约 480 字
    parsed = _parse_markdown(f"# 长章节\n\n{para}")
    chunker = HeadingChunker(ChunkParams(chunk_size=100, chunk_overlap=16))
    chunks = chunker.chunk(parsed)

    assert len(chunks) > 1
    # 第 0 块为父块（整章节），后续为细分子块
    parent = chunks[0]
    children = chunks[1:]
    assert all(c.parent_chunk_index == 0 for c in children)
    assert all(c.token_count <= 100 + 16 for c in children)
    # 首个子片段从章节开头开始
    assert children[0].content.startswith(parent.content[:20])
    # 子片段拼接覆盖全部内容（允许 overlap 造成的重复）
    joined = "".join(c.content for c in children)
    assert parent.content[-30:] in joined


def test_flat_text_no_headings():
    parsed = {
        "parser_name": "txt",
        "blocks": [
            {"type": "paragraph", "text": f"普通段落 {i}。" * 20}
            for i in range(3)
        ],
    }
    chunks = HeadingChunker(ChunkParams(chunk_size=80)).chunk(parsed)
    assert len(chunks) >= 3
    assert all(c.title_path == [] for c in chunks)


def test_cleaning_preserves_meaning():
    from backend.knowledge.chunking import clean_text

    text = "多余  空白\u3000　与\xa0不换行空格。\n\n\n\n第二段。"
    result = clean_text(text)
    assert "\n\n\n" not in result
    assert "第二段" in result


def test_empty_document():
    chunks = HeadingChunker().chunk({"parser_name": "markdown", "blocks": []})
    assert chunks == []
