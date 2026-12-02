"""RAG 多路融合检索编排与 Trace 服务：融合见 rag_fusion，改写/拒答/MCP 兜底见 rag_agent_helpers，Rerank 精排见 rerank_service。
`_chunk_reference` / `_format_citations` 以导入别名 re-export 兼容旧测试，对外接口 100% 不变。
"""
import inspect
import time
from typing import Any

import httpx
from llama_index.core.embeddings import BaseEmbedding

from src.config import settings
from src.infra.law_linker import build_case_like_patterns, extract_substantive_articles, is_law_doc
from src.infra.pkulaw_mcp import PkulawMcpClient
from src.infra.tokenizer import tokenize_for_bm25
from src.repositories.rag_repo import RagRepo
from src.schemas.rag import AskRequest, AskResponse, RetrieveResponse, SourceChunk, TraceStep
from src.services.rag_agent_helpers import format_pkulaw_hits, generate_answer, resolve_guard_and_pkulaw, rewrite_query
from src.services.rag_context_builder import expand_sources_window, extract_case_slots
from src.services.rag_fusion import chunk_reference as _chunk_reference, format_citations as _format_citations, fuse_rrf
from src.services.rerank_service import RerankService


class RagService:
    def __init__(self, repo: RagRepo, embed_model: BaseEmbedding, http_client: httpx.AsyncClient) -> None:
        self._repo = repo
        self._embed = embed_model
        self._http = http_client
        self._pkulaw = PkulawMcpClient(http_client)
        self._rerank = RerankService(http_client)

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
        """001A：委托至 rag_fusion.fuse_rrf 纯函数，保持旧内部调用可继续使用。"""
        return fuse_rrf(
            vec_rows, bm25_rows, law_rows, law_case_rows, rrf_k, top_k, law_weight, anchor_labels
        )

    async def retrieve(self, payload: AskRequest, user_groups: list[str] | None = None) -> RetrieveResponse:
        t_start = time.perf_counter()
        traces: list[TraceStep] = []
        # 002：多轮指代改写（离线规则降级 / 真实 LLM），改写词驱动后续全部检索通道（fix-001 真实计时）
        t_rw = time.perf_counter()
        effective_query, rewritten = await rewrite_query(payload.question, payload.history, self._http)
        rewrite_ms = int((time.perf_counter() - t_rw) * 1000)
        if rewritten:
            traces.append(TraceStep(
                step="0_query_rewrite", title="多轮指代改写 (Query Rewrite)", elapsed_ms=rewrite_ms,
                detail={"original": payload.question, "rewritten": effective_query},
            ))
        mode = payload.search_mode.lower().strip()
        recall_limit = max(payload.top_k * 3, 15)
        q_vec: list[float] | None = None
        bm25_query = ""
        vec_rows, bm25_rows, law_rows, law_case_rows = [], [], [], []
        gkw = lambda fn: {"user_groups": user_groups} if user_groups is not None and "user_groups" in inspect.signature(fn).parameters else {}
        if mode in ("hybrid", "vector"):
            t0 = time.perf_counter()
            q_vec = await self._embed.aget_query_embedding(effective_query)
            model_name = settings.embedding_model if settings.embedding_provider != "mock" else "LocalHashEmbedding"
            traces.append(TraceStep(
                step="1_embedding", title="向量模型编码 (Query Embedding)", elapsed_ms=int((time.perf_counter() - t0) * 1000),
                detail={"provider": settings.embedding_provider, "model": model_name, "dimension": len(q_vec)},
            ))
            t1 = time.perf_counter()
            vec_rows = await self._repo.search_vector(q_vec, recall_limit, payload.doc_ids, **gkw(self._repo.search_vector))
            traces.append(TraceStep(
                step="2_vector_recall", title="pgvector 稠密向量召回", elapsed_ms=int((time.perf_counter() - t1) * 1000),
                detail={"hit_count": len(vec_rows), "top_hits": [{"file": r["file_name"], "chunk": r["chunk_index"], "cosine": r["score"]} for r in vec_rows[:5]]},
            ))

        if mode in ("hybrid", "bm25"):
            t2 = time.perf_counter()
            unique_tokens = list(dict.fromkeys(tokenize_for_bm25(effective_query).split()))[:24]
            bm25_query = " | ".join(unique_tokens)
            bm25_rows = await self._repo.search_bm25(bm25_query, recall_limit, payload.doc_ids, **gkw(self._repo.search_bm25))
            traces.append(TraceStep(
                step="3_bm25_recall", title="PostgreSQL tsvector BM25 关键词召回", elapsed_ms=int((time.perf_counter() - t2) * 1000),
                detail={"tokens": unique_tokens, "hit_count": len(bm25_rows), "top_hits": [{"file": r["file_name"], "chunk": r["chunk_index"], "bm25": r["score"]} for r in bm25_rows[:5]]},
            ))

        # 独立法条通道：不和 200+ 案例抢 Top-15 席位，稳定捞出最相关的 3 条法条
        t_law = time.perf_counter()
        law_rows = await self._repo.search_law_chunks(q_vec, bm25_query, limit=3, doc_ids=payload.doc_ids, **gkw(self._repo.search_law_chunks))
        traces.append(TraceStep(
            step="3.2_law_recall", title="法条独立通道召回 (Law Channel)", elapsed_ms=int((time.perf_counter() - t_law) * 1000),
            detail={"hit_count": len(law_rows), "laws": [{"file": r["file_name"], "score": r["score"]} for r in law_rows]},
        ))

        # 法条 → 案例关联增强（从提问 + 独立法条通道提取实体法条，反查引用判例）
        law_texts = [effective_query] + [f"{r['file_name']} {r['content']}" for r in law_rows]
        anchors = extract_substantive_articles(law_texts, limit=4)
        anchor_labels = [f"《{a[0]}》{a[1]}" for a in anchors]
        if payload.law_boost_weight > 0 and anchors:
            t_link = time.perf_counter()
            law_case_rows = await self._repo.search_cases_by_articles(
                build_case_like_patterns(anchors), recall_limit, payload.doc_ids, **gkw(self._repo.search_cases_by_articles)
            )
            traces.append(TraceStep(
                step="3.5_law_to_case", title="法条 → 案例关联增强 (Law-to-Case)", elapsed_ms=int((time.perf_counter() - t_link) * 1000),
                detail={"anchors": anchor_labels, "weight": payload.law_boost_weight, "linked_cases": len(law_case_rows),
                        "top_cases": [r["file_name"] for r in law_case_rows[:5]]},
            ))

        t3 = time.perf_counter()
        # 003：开启 Rerank 时融合阶段先保留 max(top_k*2, 10) 候选喂给精排，再截断回 top_k
        fuse_top = max(payload.top_k * 2, 10) if payload.enable_rerank else payload.top_k
        sources = self._fuse_rrf(
            vec_rows if mode in ("hybrid", "vector") else [],
            bm25_rows if mode in ("hybrid", "bm25") else [],
            law_rows, law_case_rows, payload.rrf_k, fuse_top, payload.law_boost_weight, anchor_labels,
        )
        traces.append(TraceStep(
            step="4_fusion", title=f"多路融合与法条保底 ({mode})", elapsed_ms=int((time.perf_counter() - t3) * 1000),
            detail={"final_count": len(sources), "law_count": sum(1 for s in sources if is_law_doc(s.file_name, s.content)),
                    "law_boosted_cases": sum(1 for s in sources if s.law_link_score)},
        ))

        # 007：相邻切片扩窗（不改原 content）+ 案情槽位提取
        if payload.enable_context_window:
            sources, win_detail = await expand_sources_window(self._repo, sources, True)
            traces.append(TraceStep(step="4.2_context_window", title="相邻切片扩窗 (Context Window)", elapsed_ms=win_detail["elapsed_ms"], detail=win_detail))
        case_slots = extract_case_slots(payload.question, payload.history)

        # 003：Rerank 精排（HTTP /rerank；未配置或异常时本地词面+法条锚点降级），位于融合之后、护栏之前
        if payload.enable_rerank:
            sources, rerank_detail = await self._rerank.rerank(effective_query, sources, payload.top_k)
            traces.append(TraceStep(
                step="4.5_rerank", title="Rerank 精排 (Query-Chunk Re-rank)",
                elapsed_ms=rerank_detail.get("elapsed_ms", 0), detail=rerank_detail,
            ))

        # 002：低分护栏 + 北大法宝对照 / 自动兜底（编排下沉 helper；相关性取 vector_score 而非 RRF 分）
        pkulaw_hits, below, mcp_fallback = await resolve_guard_and_pkulaw(
            traces=traces, min_score=payload.min_score, sources=sources,
            enable_pkulaw=payload.enable_pkulaw, auto_mcp_fallback=payload.auto_mcp_fallback,
            effective_query=effective_query, top_k=payload.top_k,
            pkulaw_token=payload.pkulaw_token, pkulaw_client=self._pkulaw,
        )

        return RetrieveResponse(
            query=payload.question, search_mode=mode, provider=settings.embedding_provider,
            elapsed_ms=int((time.perf_counter() - t_start) * 1000), traces=traces, sources=sources,
            pkulaw_sources=pkulaw_hits, rewritten_query=effective_query if rewritten else None,
            refused=below, mcp_fallback_triggered=mcp_fallback, case_slots=case_slots,
        )

    async def ask(self, payload: AskRequest, user_groups: list[str] | None = None) -> AskResponse:
        res = await self.retrieve(payload, user_groups)
        if res.refused:
            # 低分拒答护栏：禁止调用回答 LLM，直接返回固定拒答文案
            res.traces.append(TraceStep(step="6_refuse", title="低分拒答（不调用回答模型）", elapsed_ms=0,
                                        detail={"min_score": payload.min_score, "mcp_fallback_triggered": res.mcp_fallback_triggered}))
            tail = "（已自动触发北大法宝 MCP 补查，仍未取得有效结果）" if res.mcp_fallback_triggered else ""
            return AskResponse(answer="未在本地知识库中检索到足够相关的法条或案例，建议补充更具体的事实或上传相关文书后再试。" + tail, **res.model_dump())
        if not res.sources and not res.pkulaw_sources:
            return AskResponse(answer="本地知识库暂未检索到相关文档片段，请先上传或入库。", **res.model_dump())
        use_llm = settings.llm_mode.lower() == "llm" and settings.llm_api_key and settings.llm_api_key != "your_api_key"
        if not use_llm:
            res.traces.append(TraceStep(step="6_llm_skip", title="生成阶段（纯检索模式 retrieve_only）", elapsed_ms=0, detail={"llm_mode": settings.llm_mode}))
            note = ""
            if res.mcp_fallback_triggered and res.pkulaw_sources:
                note = "本地知识库相关性低于阈值，已自动触发北大法宝 MCP 补查，补查结果如下：\n" + format_pkulaw_hits(res.pkulaw_sources) + "\n\n"
            answer = f"【检索模式 {res.search_mode} · 耗时 {res.elapsed_ms}ms】\n\n" + note + _format_citations(res.sources, limit=5)
            return AskResponse(answer=answer, **res.model_dump())
        t0 = time.perf_counter()
        # Review 修订：问答使用改写词；MCP 兜底命中法条一并送入回答模型，答案开头注明兜底来源
        effective_question = res.rewritten_query or payload.question
        answer = await generate_answer(
            self._http, effective_question, res.sources,
            pkulaw_sources=res.pkulaw_sources if res.mcp_fallback_triggered else None, case_slots=res.case_slots,
        )
        if res.mcp_fallback_triggered and res.pkulaw_sources:
            answer = "本地知识库相关性低于阈值，已自动触发北大法宝 MCP 补查。\n" + answer
        gen_ms = int((time.perf_counter() - t0) * 1000)
        res.traces.append(TraceStep(step="6_llm_generate", title=f"大模型归纳生成 ({settings.llm_model})", elapsed_ms=gen_ms, detail={"model": settings.llm_model, "context_chunks": len(res.sources), "answer_chars": len(answer)}))
        return AskResponse(answer=answer, **{**res.model_dump(), "elapsed_ms": res.elapsed_ms + gen_ms})
