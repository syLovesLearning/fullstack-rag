"""实体劳动法条提取与中文/阿拉伯条号归一化（屏蔽民诉法等程序法，用于法条→案例关联检索）。"""

import re

_SUBSTANTIVE_LAWS = (
    "劳动合同法实施条例",
    "劳动合同法",
    "劳动争议调解仲裁法",
    "职工带薪年休假条例",
    "企业职工带薪年休假实施办法",
    "审理劳动争议案件适用法律问题的解释",
    "劳动法",
    "职业病防治法",
)
_BLOCKED_LAWS = ("民事诉讼法", "诉讼费用交纳办法", "行政诉讼法", "仲裁办案规则")
_LAW_ART_RE = re.compile(r"(?:《)?([^《》\n，。；、]{2,32}?(?:法|条例|办法|解释)(?:[（(][^）)]{1,8}[）)])?)(?:》)?\s*(第[零〇一二三四五六七八九十百0-9]+条)")
_ART_ONLY_RE = re.compile(r"第([零〇一二三四五六七八九十百0-9]+)条")

_CN_DIGITS = {"零": 0, "〇": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_DIGITS_CN = "零一二三四五六七八九"


def cn_to_int(s: str) -> int | None:
    if s.isdigit():
        return int(s)
    total, cur = 0, 0
    for ch in s:
        if ch == "百":
            total += (cur or 1) * 100
            cur = 0
        elif ch == "十":
            total += (cur or 1) * 10
            cur = 0
        elif ch in _CN_DIGITS:
            cur = _CN_DIGITS[ch]
        else:
            return None
    val = total + cur
    return val if val > 0 else None


def int_to_cn(n: int) -> str:
    if n <= 0 or n >= 1000:
        return str(n)
    h, rem = divmod(n, 100)
    t, u = divmod(rem, 10)
    out = f"{_DIGITS_CN[h]}百" if h else ""
    if t:
        out += ("十" if t == 1 and not h else f"{_DIGITS_CN[t]}十")
    elif h and u:
        out += "零"
    if u:
        out += _DIGITS_CN[u]
    return out


def is_law_doc(file_name: str, content: str = "") -> bool:
    if file_name.startswith(("(", "（", "案例")) or content.startswith("[案例:"):
        return False
    return file_name.startswith("L") or content.startswith("[法条:") or any(
        k in file_name for k in ("法", "条例", "解释", "办法", "规定", "规则", "意见", "通知")
    )


def extract_substantive_articles(texts: list[str], limit: int = 4) -> list[tuple[str, str, str]]:
    """提取实体劳动法条锚点，返回 [(法名简称, 中文条号, 数字条号)]，屏蔽程序法。"""
    seen: set[tuple[str, int]] = set()
    anchors: list[tuple[str, str, str]] = []
    for txt in texts:
        for law_raw, art_raw in _LAW_ART_RE.findall(txt):
            if any(b in law_raw for b in _BLOCKED_LAWS):
                continue
            law_key = next((k for k in _SUBSTANTIVE_LAWS if k in law_raw), "")
            if not law_key:
                continue
            m = _ART_ONLY_RE.search(art_raw)
            num = cn_to_int(m.group(1)) if m else None
            if num and (law_key, num) not in seen:
                seen.add((law_key, num))
                anchors.append((law_key, f"第{int_to_cn(num)}条", f"第{num}条"))
                if len(anchors) >= limit:
                    return anchors
    return anchors


def build_case_like_patterns(anchors: list[tuple[str, str, str]]) -> list[str]:
    patterns: list[str] = []
    for law_key, cn_art, num_art in anchors:
        patterns.append(f"%{law_key}%{cn_art}%")
        patterns.append(f"%{law_key}%{num_art}%")
    return patterns
