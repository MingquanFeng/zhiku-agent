"""简单语言检测（zh/en）。"""


def detect_language(text: str) -> str:
    """按 CJK 字符占比粗略判断语言。"""
    if not text:
        return "en"
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    return "zh" if cjk / max(len(text), 1) > 0.1 else "en"
