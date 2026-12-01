"""中英文混合分词器：将中文连续片段拆为单字+双字词组，使 PostgreSQL simple tsvector 原生支持中文 BM25。"""

import re

_ASCII_RE = re.compile(r"[a-zA-Z0-9_.-]+")
_CJK_SEQ_RE = re.compile(r"[\u4e00-\u9fff]+")


def tokenize_for_bm25(text: str) -> str:
    """输出空格分隔的词元序列，可直接喂给 to_tsvector('simple', ...) 与 plainto_tsquery('simple', ...)。"""
    tokens: list[str] = []
    for m in _ASCII_RE.finditer(text.lower()):
        tokens.append(m.group(0))

    for m in _CJK_SEQ_RE.finditer(text):
        seq = m.group(0)
        for ch in seq:
            tokens.append(ch)
        for i in range(len(seq) - 1):
            tokens.append(seq[i : i + 2])

    return " ".join(tokens)
