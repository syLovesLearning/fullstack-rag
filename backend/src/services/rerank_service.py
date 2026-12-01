"""003 可选 Rerank 精排层。

- 配置 RERANK_BASE_URL 时调用兼容 `POST {base}/rerank` 的精排服务（Jina/智式/SiliconFlow 同款
  `{model, query, documents, top_n}` → `results:[{index, relevance_score}]` 契约）；
- 未配置或 HTTP 异常时，安全降级为「查询词面覆盖率 + 实体法条锚点」本地重排，不引入任何模型权重；
- 精排后仍保持与融合层一致的法条保底配额，避免高精度法条被挤出最终 Top-K。
"""

import time
from typing import Any

import httpx

from src.config import settings
from src.infra.law_linker import extract_substantive_articles, is_law_doc
from src.infra.tokenizer import tokenize_for_bm25
from src.schemas.rag import SourceChunk


def _is_law(chunk: SourceChunk) -> bool:
    return is_law_doc(chunk.file_name, chunk.content)


def _local_score(query: str, chunk: SourceChunk) -> float:
    """本地降级相关性：查询词元在切片中的覆盖率（0~1）+ 查询命中实体法条时给法条切片加成。"""
    q_tokens = set(tokenize_for_bm25(query).split())
    c_tokens = set(tokenize_for_bm25(chunk.content).split())
    if not q_tokens:
        return 0.0
    coverage = len(q_tokens & c_tokens) / len(q_tokens)
    has_anchor = bool(extract_substantive_articles([query], limit=1)) and _is_law(chunk)
    return coverage + (0.1 if has_anchor else 0.0)


def apply_law_floor(ordered: list[SourceChunk], top_k: int) -> list[SourceChunk]:
    """按重排顺序截断至 top_k，同时保底 1~2 条实体法条（与 rag_fusion 的法条配额一致）。"""
    selected = ordered[:top_k]
    total_law = sum(1 for c in ordered if _is_law(c))
    target = min(2 if top_k >= 5 else 1, total_law)
    have = sum(1 for c in selected if _is_law(c))
    if have >= target:
        return selected
    for law_chunk in (c for c in ordered[top_k:] if _is_law(c)):  # 候选区法条按重排序补入
        if have >= target:
            break
        for i in range(len(selected) - 1, -1, -1):  # 自末尾替换非法条项，保留 top_k 长度
            if not _is_law(selected[i]):
                selected[i] = law_chunk
                have += 1
                break
    return selected


class RerankService:
    def __init__(self, http_client: httpx.AsyncClient) -> None:
        self._http = http_client

    async def _http_rerank(self, query: str, candidates: list[SourceChunk]) -> list[SourceChunk]:
        resp = await self._http.post(
            f"{settings.rerank_base_url.rstrip('/')}/rerank",
            json={
                "model": settings.rerank_model, "query": query,
                "documents": [c.content for c in candidates], "top_n": len(candidates),
            },
            timeout=30.0,
        )
        resp.raise_for_status()
        results: list[dict[str, Any]] = resp.json().get("results", [])
        ranked = sorted(
            ((int(r["index"]), float(r.get("relevance_score", r.get("score", 0.0)))) for r in results),
            key=lambda x: x[1], reverse=True,
        )
        return [candidates[i] for i, _ in ranked if 0 <= i < len(candidates)]

    def _local_order(self, query: str, candidates: list[SourceChunk]) -> list[SourceChunk]:
        return sorted(candidates, key=lambda c: _local_score(query, c), reverse=True)

    async def rerank(
        self, query: str, candidates: list[SourceChunk], top_k: int
    ) -> tuple[list[SourceChunk], dict[str, Any]]:
        """精排并截断；返回 (top_k 切片, trace detail)。空候选直接返回。"""
        t0 = time.perf_counter()
        detail: dict[str, Any] = {"provider": "local", "degraded": False, "candidate_count": len(candidates)}
        ordered = candidates
        if not candidates:
            detail["elapsed_ms"] = 0
            return [], detail
        if settings.rerank_base_url:
            try:
                ordered = await self._http_rerank(query, candidates)
                detail.update(provider="http", model=settings.rerank_model)
            except Exception as exc:  # 500 / 超时 / 契约异常：安全降级本地，不抛 500
                ordered = self._local_order(query, candidates)
                detail.update(provider="local", degraded=True, error=f"{type(exc).__name__}: {exc}"[:200])
        else:
            ordered = self._local_order(query, candidates)
        selected = apply_law_floor(ordered, top_k)
        detail["final_count"] = len(selected)
        detail["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
        return selected, detail
