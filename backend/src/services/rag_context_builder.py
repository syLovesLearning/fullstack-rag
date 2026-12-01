"""007 上下文扩窗与多轮案情槽位提取服务。"""

import re
import time
from typing import Any
from uuid import UUID

from src.schemas.rag import SourceChunk

_SLOT_LABELS = {
    "tenure": "工龄",
    "salary": "月薪",
    "termination_reason": "解除/争议原因",
    "evidence": "证据状态",
}

_TENURE_RE = re.compile(r"(?:干了|工作了?|工龄|入职|在职|满)\s*(\d+(?:\.\d+)?\s*(?:年|个月|月))")
_SALARY_RE = re.compile(r"(?:月薪|工资|薪资|月收入|底薪)\s*(?:为|是|约|大概)?\s*(\d+(?:\.\d+)?\s*(?:元|块|k|K|万)?(?:/月)?)")
_REASON_RE = re.compile(
    r"(违法辞退|违法解除|协商解除|经济性裁员|无故辞退|裁员|辞退|开除|解雇|被动离职|被迫离职|未签劳动合同|拖欠工资|未缴社保)"
)
_EVIDENCE_RE = re.compile(
    r"(有录音|有微信记录|有聊天记录|有考勤记录|有工资条|有银行流水|有解除通知|无书面通知|口头辞退|没有书面合同|未签合同|有证据|无证据)"
)


def extract_case_slots(question: str, history: list[dict[str, str]] | None = None) -> dict[str, str]:
    """从多轮历史与当前提问中累积提取劳动法关键案情槽位。"""
    texts = [str(m.get("content") or "") for m in (history or [])[-6:] if str(m.get("role") or "") == "user"]
    texts.append(question or "")
    slots: dict[str, str] = {}
    for text in texts:
        if m := _TENURE_RE.search(text):
            slots["tenure"] = m.group(1).replace(" ", "")
        if m := _SALARY_RE.search(text):
            slots["salary"] = m.group(1).replace(" ", "")
        if m := _REASON_RE.search(text):
            slots["termination_reason"] = m.group(1)
        if m := _EVIDENCE_RE.search(text):
            slots["evidence"] = m.group(1)
    return slots


def format_case_slots_prefix(case_slots: dict[str, str]) -> str:
    """将非空案情槽位拼装为注入 LLM Prompt 的背景前缀。"""
    items = [f"{label}：{case_slots[k]}" for k, label in _SLOT_LABELS.items() if case_slots.get(k)]
    return f"[已确认案情背景] {'；'.join(items)}\n\n" if items else ""


async def expand_sources_window(
    repo: Any, sources: list[SourceChunk], enable_window: bool
) -> tuple[list[SourceChunk], dict[str, Any]]:
    """007：为命中切片批量拉取前后相邻切片，拼接为 context_text（不改写原 content）。"""
    if not enable_window or not sources:
        return sources, {"enabled": enable_window, "expanded_count": 0, "elapsed_ms": 0}
    t0 = time.perf_counter()
    known: dict[tuple[UUID, int], str] = {(s.doc_id, s.chunk_index): s.content for s in sources}
    needed: list[tuple[UUID, int]] = []
    for s in sources:
        if s.chunk_index > 0:
            needed.append((s.doc_id, s.chunk_index - 1))
        needed.append((s.doc_id, s.chunk_index + 1))
    missing = [p for p in dict.fromkeys(needed) if p not in known]

    fetched: dict[tuple[UUID, int], str] = {}
    finder = getattr(repo, "fetch_adjacent_chunks", None)
    if missing and callable(finder):
        try:
            res = await finder(missing)
            if isinstance(res, dict):
                fetched = res
        except Exception:
            fetched = {}

    adj_map = {**known, **fetched}
    expanded = 0
    for s in sources:
        prev_txt = adj_map.get((s.doc_id, s.chunk_index - 1), "") if s.chunk_index > 0 else ""
        next_txt = adj_map.get((s.doc_id, s.chunk_index + 1), "")
        parts: list[str] = []
        if prev_txt:
            parts.append(prev_txt[-220:])
        parts.append(s.content)
        if next_txt:
            parts.append(next_txt[:220])
        s.context_text = "\n".join(parts)
        if prev_txt or next_txt:
            expanded += 1

    return sources, {
        "enabled": True,
        "queried_pairs": len(missing),
        "expanded_count": expanded,
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }
