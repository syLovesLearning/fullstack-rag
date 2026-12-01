"""002 Agentic RAG 辅助逻辑：多轮指代改写、相关性归一、低分拒答与 MCP 命中格式化。

契约来源：docs/backlog/002_agentic_rag_refusal_and_mcp.md 第 2.2 节。
- 模块为纯函数/轻异步，不直接访问数据库，便于离线单测；
- 关键数学约定：RRF 融合分数量级约 1/(60+rank) ≈ 0.016，严禁直接与
  min_score（0.3~0.6）比较；相关性统一取「最大 vector_score」，
  纯 BM25（无向量分）时才回落取融合 score 最大值。
"""

import time

import httpx

from src.config import settings
from src.schemas.rag import PkulawHit, SourceChunk, TraceStep
from src.services.rag_context_builder import format_case_slots_prefix
from src.services.rag_fusion import chunk_reference

# 指代词集合（契约第 2.2 节逐字列举）
_PRONOUNS = ("它", "这", "那", "该", "上述", "前面", "这个", "那个")
_REWRITE_PROMPT = (
    "你是中文法律检索的查询改写助手。请结合对话历史，把用户最新追问中的指代词"
    "补全为一个独立、自包含的中文检索句（只输出改写后的句子本身，不要解释或引号）："
)


def _real_llm_ready() -> bool:
    """是否具备真实问答/改写模型调用条件（mock key 或 retrieve_only 均降级离线规则）。"""
    return (
        settings.llm_mode.lower() == "llm"
        and bool(settings.llm_api_key)
        and settings.llm_api_key != "your_api_key"
    )


def _rule_rewrite(question: str, history: list[dict[str, str]]) -> tuple[str, bool]:
    """确定性规则降级：含指代词且有用户历史句时，拼接最近一条用户问题。"""
    if not any(token in question for token in _PRONOUNS):
        return question, False
    last_user = ""
    for msg in reversed(history):
        if msg.get("role") == "user" and str(msg.get("content") or "").strip():
            last_user = str(msg["content"]).strip()
            break
    if not last_user:
        return question, False
    return f"{last_user} {question}", True


async def rewrite_query(
    question: str, history: list[dict[str, str]] | None, http_client: httpx.AsyncClient
) -> tuple[str, bool]:
    """结合 history 把指代词追问改写为独立检索句；返回 (effective_query, rewritten)。"""
    recent = (history or [])[-6:]
    if not recent:
        return question, False
    if not _real_llm_ready():
        return _rule_rewrite(question, recent)
    messages: list[dict[str, str]] = [
        *[{"role": m.get("role", "user"), "content": str(m.get("content", ""))} for m in recent],
        {"role": "user", "content": f"{_REWRITE_PROMPT}\n最新追问：{question}"},
    ]
    try:
        resp = await http_client.post(
            f"{settings.llm_base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            json={"model": settings.llm_model, "temperature": 0.0, "messages": messages},
            timeout=30.0,
        )
        resp.raise_for_status()
        rewritten = str(resp.json()["choices"][0]["message"]["content"]).strip()
        return (rewritten, True) if rewritten else (question, False)
    except Exception:
        # 超时/异常安全降级到确定性规则（无指代词时即原样返回）
        return _rule_rewrite(question, recent)


def compute_max_relevance(sources: list[SourceChunk]) -> float:
    """取最高相关性：优先全部非 None 的 vector_score；纯 BM25 时回落融合 score。"""
    if not sources:
        return 0.0
    vec_scores = [s.vector_score for s in sources if s.vector_score is not None]
    if vec_scores:
        return max(vec_scores)
    return max(float(s.score) for s in sources)


def should_refuse(sources: list[SourceChunk], min_score: float) -> tuple[bool, float]:
    """返回 (below_threshold, max_relevance)；min_score 默认 0 即关闭护栏。"""
    max_rel = compute_max_relevance(sources)
    return (min_score > 0 and max_rel < min_score), max_rel


def format_pkulaw_hits(hits: list[PkulawHit], limit: int = 5) -> str:
    """纯检索模式下格式化 MCP 兜底命中条目（与 rag_fusion.format_citations 风格一致）。"""
    parts: list[str] = []
    for i, h in enumerate(hits[:limit], 1):
        meta = f"（{h.meta}）" if h.meta else ""
        snippet = (h.content or "").strip().replace("\n", " ")
        parts.append(f"[MCP{i}] {h.title}{meta}\n    原文：{snippet[:110]}")
    return "\n\n".join(parts)


async def generate_answer(
    http_client: httpx.AsyncClient,
    question: str,
    sources: list[SourceChunk],
    pkulaw_sources: list[PkulawHit] | None = None,
    case_slots: dict[str, str] | None = None,
) -> str:
    """002/007：回答模型调用（优先使用扩窗 context_text，注入已确认案情槽位，严禁编造）。"""
    parts = [f"[{i + 1}] {chunk_reference(s)[0]}（{s.file_name} 片段#{s.chunk_index}）\n{s.context_text or s.content}" for i, s in enumerate(sources)]
    for i, h in enumerate(pkulaw_sources or [], 1):
        meta = f"（{h.meta}）" if h.meta else ""
        parts.append(f"[MCP{i}] {h.title}{meta}（北大法宝 MCP 补查）\n{h.content}")
    system_prompt = (
        "你是一个严谨且通俗易懂的劳动法知识库助手。请严格依据下方检索到的参考片段回答，"
        "按以下结构输出并在结论后用 [1]、[2] 标明出处（严禁编造片段中未提及的法条或金额）：\n"
        "1. 一句话直接结论（用通俗语言先答核心问题）\n"
        "2. 法律条文依据（优先引用命中的法条原文或条款号；若片段中仅有判例未含法条原文，明确注明）\n"
        "3. 相似裁判案例参考（提炼命中案例的关键事实与法院最终判法）\n"
        "4. 实务注意点（举证要点或常见风险）"
    )
    slots_prefix = format_case_slots_prefix(case_slots or {})
    resp = await http_client.post(
        f"{settings.llm_base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {settings.llm_api_key}"},
        json={"model": settings.llm_model, "temperature": 0.2, "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"{slots_prefix}参考片段：\n\n" + "\n\n---\n\n".join(parts) + f"\n\n用户问题：{question}"},
        ]},
        timeout=120.0,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


async def resolve_guard_and_pkulaw(
    *,
    traces: list[TraceStep],
    min_score: float,
    sources: list[SourceChunk],
    enable_pkulaw: bool,
    auto_mcp_fallback: bool,
    effective_query: str,
    top_k: int,
    pkulaw_token: str | None,
    pkulaw_client,
) -> tuple[list[PkulawHit], bool, bool]:
    """002 编排（自 rag_service 下沉，行为不变）：低分护栏 + 北大法宝对照 / 自动兜底。

    原地向 traces 追加 `4.5_score_guard` 与 `5_pkulaw_mcp[_fallback]`，
    返回 (pkulaw_hits, refused, mcp_fallback_triggered)。
    """
    below, max_rel = should_refuse(sources, min_score)
    traces.append(TraceStep(
        step="4.5_score_guard", title="低分拒答护栏 (Score Guard)", elapsed_ms=0,
        detail={"max_relevance": round(max_rel, 4), "min_score": min_score, "below_threshold": below},
    ))
    hits: list[PkulawHit] = []
    fallback = False
    if enable_pkulaw:
        t4 = time.perf_counter()
        res = await pkulaw_client.search_laws(effective_query, top_k, pkulaw_token)
        hits = [PkulawHit(**item) for item in res.get("items", [])]
        traces.append(TraceStep(
            step="5_pkulaw_mcp", title="北大法宝 MCP 法规检索对照", elapsed_ms=int((time.perf_counter() - t4) * 1000),
            detail={"hit_count": len(hits), "error": res.get("error") or None},
        ))
    elif below and auto_mcp_fallback:
        # 本地低分且未显式开 MCP：自动兜底补查，命中有效条目即解除拒答
        fallback = True
        t4 = time.perf_counter()
        res = await pkulaw_client.search_laws(effective_query, top_k, pkulaw_token)
        hits = [PkulawHit(**item) for item in res.get("items", [])]
        if hits:
            below = False
        traces.append(TraceStep(
            step="5_pkulaw_mcp_fallback", title="低分自动触发北大法宝 MCP 补查", elapsed_ms=int((time.perf_counter() - t4) * 1000),
            detail={"hit_count": len(hits), "rescued": not below, "error": res.get("error") or None},
        ))
    return hits, below, fallback
