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


def _encode_token(tok: str) -> str:
    """非 ASCII（中文）词元 → 纯 ASCII：`z` + 每字符 4 位小写 hex；ASCII 词元原样（英文已 lower）。"""
    if tok.isascii():
        return tok
    return "z" + "".join(f"{ord(ch):04x}" for ch in tok)


def encode_bm25_tokens(text: str) -> str:
    """跨平台 BM25 编码（003）：先单字+双字分词，再把中文词元映射为纯 ASCII（如 '中'->'z4e2d'），
    英文/数字保持原样并去重。入库写 tsv 与查询拼 tsquery 必须同源调用本函数——纯 ASCII 词元使
    PostgreSQL `simple` 配置在 macOS / Windows / Linux 任意 libc locale 下分词结果 100% 一致，
    无需额外 DB 扩展或改表结构（解决 macOS PG17 libc 把汉字归类为 blank 致中文 0 命中的陷阱）。"""
    return " ".join(dict.fromkeys(_encode_token(t) for t in tokenize_for_bm25(text).split()))
