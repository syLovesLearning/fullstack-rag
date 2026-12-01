"""RAG 多路融合检索（Vector + BM25 + 独立法条通道 + 法条→案例关联加权）与 Trace 服务。"""

import re
import time
from typing import Any

import httpx
from llama_index.core.embeddings import BaseEmbedding

from src.config import settings
from src.infra.law_linker import build_case_like_patterns, extract_substantive_articles, is_law_doc
from src.infra.pkulaw_mcp import PkulawMcpClient
from src.infra.tokenizer import tokenize_for_bm25
from src.repositories.rag_repo import RagRepo
from src.schemas.rag import AskRequest, AskResponse, PkulawHit, RetrieveResponse, SourceChunk, TraceStep

_ART_RE = re.compile(r"第[零〇一二三四五六七八九十百千0-9]+条")
_URL_RE = re.compile(r"https?://[^\s，。；、）)）\"]+")
_LAW_RE = re.compile(r"中华人民共和国[^，。；、\s]{0,40}")


def _chunk_reference(chunk: SourceChunk) -> tuple[str, str]:
    text = chunk.content or ""
    law, art, url = _LAW_RE.search(text), _ART_RE.search(text), _URL_RE.search(text)
    label = law.group(0) if law else ""
    if art:
        label = f"{label}　{art.group(0)}" if label else art.group(0)
    return (label or chunk.file_name), (url.group(0) if url else "")


def _format_citations(sources: list[SourceChunk], limit: int = 5) -> str:
    parts: list[str] = []
    for i, s in enumerate(sources[:limit], 1):
        label, url = _chunk_reference(s)
        snippet = (s.content or "").strip().replace("\n", " ")
        head = f"[{i}] {label}\n    出处：{s.file_name} · 片段 #{s.chunk_index}"
        if url:
            head += f"\n    链接：{url}"
        parts.append(f"{head}\n    原文：{snippet[:110]}")
    return "\n\n".join(parts)


class RagService:
    def __init__(self, repo: RagRepo, embed_model: BaseEmbedding, http_client: httpx.AsyncClient) -> None:
        self._repo = repo
        self._embed = embed_model
        self._http = http_client
        self._pkulaw = PkulawMcpClient(http_client)

    def _fuse_rrf(
        self,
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

    async def retrieve(self, payload: AskRequest) -> RetrieveResponse:
        t_start = time.perf_counter()
        traces: list[TraceStep] = []
        mode = payload.search_mode.lower().strip()
        recall_limit = max(payload.top_k * 3, 15)
        q_vec: list[float] | None = None
        bm25_query = ""
        vec_rows, bm25_rows, law_rows, law_case_rows = [], [], [], []

        if mode in ("hybrid", "vector"):
            t0 = time.perf_counter()
            q_vec = await self._embed.aget_query_embedding(payload.question)
            model_name = settings.embedding_model if settings.embedding_provider != "mock" else "LocalHashEmbedding"
            traces.append(TraceStep(
                step="1_embedding", title="向量模型编码 (Query Embedding)", elapsed_ms=int((time.perf_counter() - t0) * 1000),
                detail={"provider": settings.embedding_provider, "model": model_name, "dimension": len(q_vec)},
            ))
            t1 = time.perf_counter()
            vec_rows = await self._repo.search_vector(q_vec, recall_limit, payload.doc_ids)
            traces.append(TraceStep(
                step="2_vector_recall", title="pgvector 稠密向量召回", elapsed_ms=int((time.perf_counter() - t1) * 1000),
                detail={"hit_count": len(vec_rows), "top_hits": [{"file": r["file_name"], "chunk": r["chunk_index"], "cosine": r["score"]} for r in vec_rows[:5]]},
            ))

        if mode in ("hybrid", "bm25"):
            t2 = time.perf_counter()
            unique_tokens = list(dict.fromkeys(tokenize_for_bm25(payload.question).split()))[:24]
            bm25_query = " | ".join(unique_tokens)
            bm25_rows = await self._repo.search_bm25(bm25_query, recall_limit, payload.doc_ids)
            traces.append(TraceStep(
                step="3_bm25_recall", title="PostgreSQL tsvector BM25 关键词召回", elapsed_ms=int((time.perf_counter() - t2) * 1000),
                detail={"tokens": unique_tokens, "hit_count": len(bm25_rows), "top_hits": [{"file": r["file_name"], "chunk": r["chunk_index"], "bm25": r["score"]} for r in bm25_rows[:5]]},
            ))

        # 独立法条通道：不和 200+ 案例抢 Top-15 席位，稳定捞出最相关的 3 条法条
        t_law = time.perf_counter()
        law_rows = await self._repo.search_law_chunks(q_vec, bm25_query, limit=3, doc_ids=payload.doc_ids)
        traces.append(TraceStep(
            step="3.2_law_recall", title="法条独立通道召回 (Law Channel)", elapsed_ms=int((time.perf_counter() - t_law) * 1000),
            detail={"hit_count": len(law_rows), "laws": [{"file": r["file_name"], "score": r["score"]} for r in law_rows]},
        ))

        # 法条 → 案例关联增强（从提问 + 独立法条通道提取实体法条，反查引用判例）
        law_texts = [payload.question] + [f"{r['file_name']} {r['content']}" for r in law_rows]
        anchors = extract_substantive_articles(law_texts, limit=4)
        anchor_labels = [f"《{a[0]}》{a[1]}" for a in anchors]
        if payload.law_boost_weight > 0 and anchors:
            t_link = time.perf_counter()
            law_case_rows = await self._repo.search_cases_by_articles(
                build_case_like_patterns(anchors), recall_limit, payload.doc_ids
            )
            traces.append(TraceStep(
                step="3.5_law_to_case", title="法条 → 案例关联增强 (Law-to-Case)", elapsed_ms=int((time.perf_counter() - t_link) * 1000),
                detail={"anchors": anchor_labels, "weight": payload.law_boost_weight, "linked_cases": len(law_case_rows),
                        "top_cases": [r["file_name"] for r in law_case_rows[:5]]},
            ))

        t3 = time.perf_counter()
        sources = self._fuse_rrf(
            vec_rows if mode in ("hybrid", "vector") else [],
            bm25_rows if mode in ("hybrid", "bm25") else [],
            law_rows, law_case_rows, payload.rrf_k, payload.top_k, payload.law_boost_weight, anchor_labels,
        )
        traces.append(TraceStep(
            step="4_fusion", title=f"多路融合与法条保底 ({mode})", elapsed_ms=int((time.perf_counter() - t3) * 1000),
            detail={"final_count": len(sources), "law_count": sum(1 for s in sources if is_law_doc(s.file_name, s.content)),
                    "law_boosted_cases": sum(1 for s in sources if s.law_link_score)},
        ))

        pkulaw_hits: list[PkulawHit] = []
        if payload.enable_pkulaw:
            t4 = time.perf_counter()
            pku_res = await self._pkulaw.search_laws(payload.question, payload.top_k, payload.pkulaw_token)
            pkulaw_hits = [PkulawHit(**item) for item in pku_res.get("items", [])]
            traces.append(TraceStep(
                step="5_pkulaw_mcp", title="北大法宝 MCP 法规检索对照", elapsed_ms=int((time.perf_counter() - t4) * 1000),
                detail={"hit_count": len(pkulaw_hits), "error": pku_res.get("error") or None},
            ))

        return RetrieveResponse(
            query=payload.question, search_mode=mode, provider=settings.embedding_provider,
            elapsed_ms=int((time.perf_counter() - t_start) * 1000), traces=traces, sources=sources, pkulaw_sources=pkulaw_hits,
        )

    async def _generate_answer(self, question: str, sources: list[SourceChunk]) -> str:
        parts = [f"[{i + 1}] {_chunk_reference(s)[0]}（{s.file_name} 片段#{s.chunk_index}）\n{s.content}" for i, s in enumerate(sources)]
        system_prompt = (
            "你是一个严谨且通俗易懂的劳动法知识库助手。请严格依据下方检索到的参考片段回答，"
            "按以下结构输出并在结论后用 [1]、[2] 标明出处（严禁编造片段中未提及的法条或金额）：\n"
            "1. 一句话直接结论（用通俗语言先答核心问题）\n"
            "2. 法律条文依据（优先引用命中的法条原文或条款号；若片段中仅有判例未含法条原文，明确注明）\n"
            "3. 相似裁判案例参考（提炼命中案例的关键事实与法院最终判法）\n"
            "4. 实务注意点（举证要点或常见风险）"
        )
        resp = await self._http.post(
            f"{settings.llm_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            json={"model": settings.llm_model, "temperature": 0.2, "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": "参考片段：\n\n" + "\n\n---\n\n".join(parts) + f"\n\n用户问题：{question}"},
            ]},
            timeout=120.0,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    async def ask(self, payload: AskRequest) -> AskResponse:
        res = await self.retrieve(payload)
        if not res.sources:
            return AskResponse(answer="本地知识库暂未检索到相关文档片段，请先上传或入库。", **res.model_dump())
        use_llm = settings.llm_mode.lower() == "llm" and settings.llm_api_key and settings.llm_api_key != "your_api_key"
        if not use_llm:
            res.traces.append(TraceStep(step="6_llm_skip", title="生成阶段（纯检索模式 retrieve_only）", elapsed_ms=0, detail={"llm_mode": settings.llm_mode}))
            answer = f"【检索模式 {res.search_mode} · 耗时 {res.elapsed_ms}ms】\n\n" + _format_citations(res.sources, limit=5)
            return AskResponse(answer=answer, **res.model_dump())
        t0 = time.perf_counter()
        answer = await self._generate_answer(payload.question, res.sources)
        gen_ms = int((time.perf_counter() - t0) * 1000)
        res.traces.append(TraceStep(step="6_llm_generate", title=f"大模型归纳生成 ({settings.llm_model})", elapsed_ms=gen_ms, detail={"model": settings.llm_model}))
        return AskResponse(answer=answer, **{**res.model_dump(), "elapsed_ms": res.elapsed_ms + gen_ms})
