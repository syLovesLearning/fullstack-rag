"""RAG 纯逻辑工具：引用标签提取、引用清单格式化与四路 RRF 融合。

001A 重构：自原 rag_service.py 逐字搬迁，不依赖数据库或 HTTP，可独立单测。
四路 = 向量 / tsvector BM25 / 独立法条通道 / 法条→案例关联加权。
"""

import re
from typing import Any

from src.infra.law_linker import is_law_doc
from src.schemas.rag import SourceChunk

_ART_RE = re.compile(r"第[零〇一二三四五六七八九十百千0-9]+条")
_URL_RE = re.compile(r"https?://[^\s，。；、）)）\"]+")
_LAW_RE = re.compile(r"中华人民共和国[^，。；、\s]{0,40}")


def chunk_reference(chunk: SourceChunk) -> tuple[str, str]:
    text = chunk.content or ""
    law, art, url = _LAW_RE.search(text), _ART_RE.search(text), _URL_RE.search(text)
    label = law.group(0) if law else ""
    if art:
        label = f"{label}　{art.group(0)}" if label else art.group(0)
    return (label or chunk.file_name), (url.group(0) if url else "")


def format_citations(sources: list[SourceChunk], limit: int = 5) -> str:
    parts: list[str] = []
    for i, s in enumerate(sources[:limit], 1):
        label, url = chunk_reference(s)
        snippet = (s.content or "").strip().replace("\n", " ")
        head = f"[{i}] {label}\n    出处：{s.file_name} · 片段 #{s.chunk_index}"
        if url:
            head += f"\n    链接：{url}"
        parts.append(f"{head}\n    原文：{snippet[:110]}")
    return "\n\n".join(parts)


def fuse_rrf(
    vec_rows: list[dict[str, Any]],
    bm25_rows: list[dict[str, Any]],
    law_rows: list[dict[str, Any]],
    law_case_rows: list[dict[str, Any]],
    rrf_k: int,
    top_k: int,
    law_weight: float,
    anchor_labels: list[str],
) -> list[SourceChunk]:
    merged: dict[str, dict[str, Any]] = {}
    for rank, row in enumerate(vec_rows, start=1):
        cid = str(row["chunk_id"])
        merged[cid] = {
            **row, "score": 1.0 / (rrf_k + rank), "vector_score": row["score"],
            "vector_rank": rank, "bm25_score": None, "bm25_rank": None,
            "law_link_score": None, "linked_articles": [],
        }
    for rank, row in enumerate(bm25_rows, start=1):
        cid = str(row["chunk_id"])
        add = 1.0 / (rrf_k + rank)
        if cid in merged:
            merged[cid]["score"] += add
            merged[cid]["bm25_score"], merged[cid]["bm25_rank"] = row["score"], rank
        else:
            merged[cid] = {
                **row, "score": add, "vector_score": None, "vector_rank": None,
                "bm25_score": row["score"], "bm25_rank": rank,
                "law_link_score": None, "linked_articles": [],
            }
    for rank, row in enumerate(law_case_rows, start=1):
        cid = str(row["chunk_id"])
        boost = round(law_weight / (rrf_k + rank), 5)
        if cid in merged:
            merged[cid]["score"] += boost
            merged[cid]["law_link_score"] = boost
            merged[cid]["linked_articles"] = anchor_labels
        else:
            merged[cid] = {
                **row, "score": boost, "vector_score": None, "vector_rank": None,
                "bm25_score": None, "bm25_rank": None,
                "law_link_score": boost, "linked_articles": anchor_labels,
            }

    all_ranked = sorted(merged.values(), key=lambda x: x["score"], reverse=True)
    selected = all_ranked[:top_k]

    # 独立法条保底：确保至少 1-2 条独立召回的法条原文进入最终 Top-K 供问答引用
    if law_rows and top_k >= 2:
        seen_ids = {str(x["chunk_id"]) for x in selected}
        law_quota = 2 if top_k >= 5 else 1
        existing_laws = sum(1 for x in selected if is_law_doc(x["file_name"], x["content"]))
        for row in law_rows:
            if existing_laws >= law_quota:
                break
            cid = str(row["chunk_id"])
            if cid in seen_ids:
                continue
            law_item = {
                **row, "score": round(float(row["score"]), 5),
                "vector_score": row["score"], "vector_rank": None,
                "bm25_score": None, "bm25_rank": None,
                "law_link_score": None, "linked_articles": [],
            }
            selected = [law_item] + selected[: top_k - 1]
            seen_ids.add(cid)
            existing_laws += 1

    for item in selected:
        item["score"] = round(float(item["score"]), 5)
    return [SourceChunk(**item) for item in selected]
