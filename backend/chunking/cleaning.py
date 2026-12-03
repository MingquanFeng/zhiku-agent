"""文本清洗（M-04，PRD 7.2）。

清洗后的文本只用于分块与检索，不替换或破坏原始文件（PRD 7.2 架构约束）。
"""

import re
import unicodedata

_WS_RUN = re.compile(r"[ \t]+")
_BREAKABLE_LINE = re.compile(r"[^\S\n]*\n[^\S\n]*\n+")  # 连续空行压缩


def clean_text(text: str) -> str:
    """规范化空白、统一 Unicode、修复断行。保留有意义的标点和格式。"""
    text = unicodedata.normalize("NFKC", text)
    text = _WS_RUN.sub(" ", text)
    text = _BREAKABLE_LINE.sub("\n\n", text)
    # 非换行处的不换行空格清为普通空格，换行保留
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def estimate_tokens(text: str) -> int:
    """粗略 token 估计（CJK 按字计，其余按 ~4 字符/token）。"""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    rest = len(text) - cjk
    return cjk + max(rest // 4, 1 if rest else 0)
