"""013a 结构化案例/法条卡片提取与 Prompt 格式化（纯内存聚合，无 IO 副作用）。"""

from typing import Any

from src.infra.law_linker import is_law_doc
from src.schemas.rag import CaseCard, SourceChunk


async def _load_doc_map(repo: Any) -> dict[Any, dict[str, Any]]:
    """读取文档元数据字典（按 id 索引）；无该方法、非列表或异常时降级为空字典。"""
    finder = getattr(repo, "list_documents", None)
    if not callable(finder):
        return {}
    try:
        result = finder()
        if hasattr(result, "__await__"):
            result = await result
    except Exception:  # noqa: BLE001 — 卡片属于增强信息，任何异常均安全降级
        return {}
    if not isinstance(result, list):
        return {}
    return {d.get("id"): d for d in result if isinstance(d, dict) and d.get("id")}


def _first_text(items: list[Any], limit: int = 3) -> list[str]:
    out: list[str] = []
    for item in items:
        text = str(item or "").strip()
        if text and text not in out:
            out.append(text[:120])
        if len(out) >= limit:
            break
    return out


def _card_from_doc(doc: dict[str, Any] | None, chunk: SourceChunk) -> CaseCard:
    meta = doc or {}
    detail = meta.get("case_detail") if isinstance(meta.get("case_detail"), dict) else {}
    claim_items = [it for it in (detail.get("claim_items") or []) if isinstance(it, dict)]

    citations = _first_text([it.get("citation") for it in claim_items], 3)
    if not citations:
        citations = _first_text(meta.get("claims") or [], 3)
    key_facts = _first_text([it.get("key_fact") for it in claim_items], 3)
    if not key_facts:
        key_facts = [chunk.content.strip()[:120]] if chunk.content.strip() else []
    outcomes = _first_text([it.get("outcome") for it in claim_items], 3)
    if not outcomes:
        outcomes = _first_text(meta.get("outcomes") or [], 3)

    return CaseCard(
        doc_id=chunk.doc_id,
        file_name=str(meta.get("file_name") or chunk.file_name),
        card_type="law" if is_law_doc(chunk.file_name, chunk.content) else "case",
        favor_party=str(meta.get("favor_party") or "unknown"),
        favor_reason=str(meta.get("favor_reason") or ""),
        citations=citations,
        key_facts=key_facts,
        outcomes=outcomes,
    )


async def build_case_cards(repo: Any, sources: list[SourceChunk], limit: int = 12) -> list[CaseCard]:
    """按 doc_id 首次出现顺序去重（最多 limit 篇），每篇生成 1 张结构化卡片。"""
    seen: set[Any] = set()
    picked: list[SourceChunk] = []
    for chunk in sources:
        if chunk.doc_id in seen:
            continue
        seen.add(chunk.doc_id)
        picked.append(chunk)
        if len(picked) >= limit:
            break
    docs = await _load_doc_map(repo)
    return [_card_from_doc(docs.get(chunk.doc_id), chunk) for chunk in picked]


def format_cards_for_prompt(cards: list[CaseCard]) -> str:
    """每张卡片拼装为一行：`[卡片N] 《文件名》 | 立场 | 法条 | 事实 | 判项`。"""
    lines: list[str] = []
    for i, card in enumerate(cards, 1):
        lines.append(
            " | ".join([
                f"[卡片{i}] 《{card.file_name}》",
                f"立场:{card.favor_party}",
                f"法条:{'; '.join(card.citations) or '未载明'}",
                f"事实:{'; '.join(card.key_facts) or '未载明'}",
                f"判项:{'; '.join(card.outcomes) or '未载明'}",
            ])
        )
    return "\n".join(lines)
