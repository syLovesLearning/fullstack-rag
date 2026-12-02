"""008 SSE 流式问答服务：先推送检索 Trace 与命中片段，再流式推送回答增量。"""

import json
import time
from collections.abc import AsyncIterator
from typing import Any

from src.config import settings
from src.schemas.rag import AskRequest, RetrieveResponse, TraceStep
from src.services.case_card_service import build_case_cards, format_cards_for_prompt
from src.services.rag_agent_helpers import format_pkulaw_hits
from src.services.rag_context_builder import format_case_slots_prefix
from src.services.rag_fusion import chunk_reference, format_citations
from src.services.rag_service import RagService

_SYSTEM_PROMPT = (
    "你是一个严谨且通俗易懂的劳动法知识库助手。请严格依据下方检索到的参考片段回答，"
    "按以下结构输出并在结论后用 [1]、[2] 标明出处（严禁编造片段中未提及的法条或金额）：\n"
    "1. 一句话直接结论（用通俗语言先答核心问题）\n"
    "2. 法律条文依据（优先引用命中的法条原文或条款号；若片段中仅有判例未含法条原文，明确注明）\n"
    "3. 相似裁判案例参考（提炼命中案例的关键事实与法院最终判法）\n"
    "4. 实务注意点（举证要点或常见风险）"
)

_SYNTHESIS_PROMPT = (
    "你是中国劳动法案例全景归纳助手。请基于下方结构化案例卡片与检索片段，输出条理清晰的案例+法条清单：\n"
    "1. 按支持立场分组（偏劳动者 / 偏用人单位 / 部分支持 / 未判定）；\n"
    "2. 每组逐条列出：案名、核心行为/事实、适用法条、具体判赔金额或判项；\n"
    "3. 结尾总结共性裁判要点与实务提示；严禁编造卡片未提及的法条或金额，无法确定处标注「未载明」。"
)


def format_sse(event: str, data: Any) -> str:
    payload = json.dumps(data, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {payload}\n\n"


def _build_messages(
    res: RetrieveResponse, question: str, answer_style: str = "standard"
) -> list[dict[str, str]]:
    parts = [
        f"[{i + 1}] {chunk_reference(s)[0]}（{s.file_name} 片段#{s.chunk_index}）\n{s.context_text or s.content}"
        for i, s in enumerate(res.sources)
    ]
    if res.mcp_fallback_triggered:
        for i, h in enumerate(res.pkulaw_sources, 1):
            meta = f"（{h.meta}）" if h.meta else ""
            parts.append(f"[MCP{i}] {h.title}{meta}（北大法宝 MCP 补查）\n{h.content}")
    slots_prefix = format_case_slots_prefix(res.case_slots)
    if answer_style == "synthesis":
        system = _SYNTHESIS_PROMPT
        cards_prefix = format_cards_for_prompt(res.case_cards) + "\n\n" if res.case_cards else ""
    else:
        system = _SYSTEM_PROMPT
        cards_prefix = ""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": f"{slots_prefix}{cards_prefix}参考片段：\n\n" + "\n\n---\n\n".join(parts) + f"\n\n用户问题：{question}"},
    ]


async def stream_ask(rag_service: RagService, payload: AskRequest) -> AsyncIterator[str]:
    """执行检索并按 retrieval -> delta* -> done (或 error) 顺序输出 SSE 帧。"""
    try:
        res = await rag_service.retrieve(payload)
        if payload.answer_style == "synthesis":
            res.case_cards = await build_case_cards(rag_service._repo, res.sources, limit=12)
        yield format_sse("retrieval", res.model_dump(mode="json"))

        if res.refused:
            tail = "（已自动触发北大法宝 MCP 补查，仍未取得有效结果）" if res.mcp_fallback_triggered else ""
            msg = "未在本地知识库中检索到足够相关的法条或案例，建议补充更具体的事实或上传相关文书后再试。" + tail
            tr = TraceStep(step="6_refuse", title="低分拒答（不调用回答模型）", elapsed_ms=0,
                           detail={"min_score": payload.min_score, "mcp_fallback_triggered": res.mcp_fallback_triggered})
            yield format_sse("delta", {"content": msg})
            yield format_sse("done", {"elapsed_ms": res.elapsed_ms, "ttft_ms": None, "gen_ms": 0, "trace": tr.model_dump(mode="json")})
            return

        if not res.sources and not res.pkulaw_sources:
            yield format_sse("delta", {"content": "本地知识库暂未检索到相关文档片段，请先上传或入库。"})
            yield format_sse("done", {"elapsed_ms": res.elapsed_ms, "ttft_ms": None, "gen_ms": 0})
            return

        use_llm = settings.llm_mode.lower() == "llm" and settings.llm_api_key and settings.llm_api_key != "your_api_key"
        if not use_llm:
            note = (
                "本地知识库相关性低于阈值，已自动触发北大法宝 MCP 补查，补查结果如下：\n"
                + format_pkulaw_hits(res.pkulaw_sources) + "\n\n"
            ) if (res.mcp_fallback_triggered and res.pkulaw_sources) else ""
            ans = f"【检索模式 {res.search_mode} · 耗时 {res.elapsed_ms}ms】\n\n" + note + format_citations(res.sources, limit=5)
            tr = TraceStep(step="6_llm_skip", title="生成阶段（纯检索模式 retrieve_only）", elapsed_ms=0, detail={"llm_mode": settings.llm_mode})
            yield format_sse("delta", {"content": ans})
            yield format_sse("done", {"elapsed_ms": res.elapsed_ms, "ttft_ms": None, "gen_ms": 0, "trace": tr.model_dump(mode="json")})
            return

        t0 = time.perf_counter()
        total_chars = 0
        ttft_ms: int | None = None
        if res.mcp_fallback_triggered and res.pkulaw_sources:
            prefix = "本地知识库相关性低于阈值，已自动触发北大法宝 MCP 补查。\n"
            total_chars += len(prefix)
            yield format_sse("delta", {"content": prefix})

        effective_q = res.rewritten_query or payload.question
        async with rag_service._http.stream(
            "POST",
            f"{settings.llm_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            json={"model": settings.llm_model, "temperature": 0.2, "stream": True, "messages": _build_messages(res, effective_q, payload.answer_style)},
            timeout=120.0,
        ) as resp:
            resp.raise_for_status()
            async for line in resp.aiter_lines():
                s = line.strip()
                if not s.startswith("data:"):
                    continue
                body = s[5:].strip()
                if body == "[DONE]":
                    break
                try:
                    obj = json.loads(body)
                    delta = str(obj["choices"][0]["delta"].get("content") or "")
                except Exception:
                    delta = ""
                if delta:
                    if ttft_ms is None:  # fix-001：首个非空增量即首字延迟
                        ttft_ms = int((time.perf_counter() - t0) * 1000)
                    total_chars += len(delta)
                    yield format_sse("delta", {"content": delta})

        gen_ms = int((time.perf_counter() - t0) * 1000)
        tr = TraceStep(
            step="6_llm_generate", title=f"大模型流式生成 ({settings.llm_model})", elapsed_ms=gen_ms,
            detail={"model": settings.llm_model, "context_chunks": len(res.sources), "answer_chars": total_chars, "ttft_ms": ttft_ms},
        )
        yield format_sse("done", {"elapsed_ms": res.elapsed_ms + gen_ms, "ttft_ms": ttft_ms, "gen_ms": gen_ms, "trace": tr.model_dump(mode="json")})
    except Exception as exc:  # noqa: BLE001
        yield format_sse("error", {"message": str(exc)})
