"""RAG 检索 Trace、双路混合检索、法条→案例关联增强与评测集模型。"""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class DocumentOut(BaseModel):
    id: UUID
    file_name: str
    file_size: int
    status: str
    total_chunks: int = 0
    processed_chunks: int = 0
    error_msg: str = ""
    claims: list[str] = Field(default_factory=list)
    outcomes: list[str] = Field(default_factory=list)
    favor_party: str = "unknown"
    favor_reason: str = ""
    case_detail: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class ChunkItem(BaseModel):
    id: UUID
    doc_id: UUID
    chunk_index: int
    char_count: int
    content: str


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    doc_ids: list[UUID] | None = None
    search_mode: str = Field(default="hybrid")  # hybrid | vector | bm25
    rrf_k: int = Field(default=60, ge=1, le=200)
    law_boost_weight: float = Field(default=0.35, ge=0.0, le=2.0)
    enable_pkulaw: bool = Field(default=False)
    pkulaw_token: str | None = None
    # 002：多轮历史（最多取最近 6 条 {role, content}）、低分拒答阈值（默认 0 关闭护栏）
    history: list[dict[str, str]] = Field(default_factory=list)
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)
    auto_mcp_fallback: bool = False
    # 003：是否对四路融合候选做 Rerank 精排（默认关闭，保持旧行为；无 RERANK_BASE_URL 时走本地降级）
    enable_rerank: bool = False
    # 007：是否开启相邻切片扩窗（默认关闭）
    enable_context_window: bool = False
    # 013a：回答风格（standard | synthesis 全景归纳）
    answer_style: str = Field(default="standard")


class SourceChunk(BaseModel):
    chunk_id: UUID
    doc_id: UUID
    file_name: str
    chunk_index: int
    score: float
    vector_score: float | None = None
    vector_rank: int | None = None
    bm25_score: float | None = None
    bm25_rank: int | None = None
    law_link_score: float | None = None
    linked_articles: list[str] = Field(default_factory=list)
    content: str
    context_text: str | None = None


class CaseCard(BaseModel):
    doc_id: UUID
    file_name: str
    card_type: str = "case"
    favor_party: str = "unknown"
    favor_reason: str = ""
    citations: list[str] = Field(default_factory=list)
    key_facts: list[str] = Field(default_factory=list)
    outcomes: list[str] = Field(default_factory=list)


class PkulawHit(BaseModel):
    rank: int
    title: str
    meta: str = ""
    content: str
    citation: str = ""
    raw: Any = None


class McpFetchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=5, ge=1, le=20)
    endpoint_url: str | None = None
    tool_name: str | None = None
    pkulaw_token: str | None = None
    filters: dict[str, Any] | None = None
    ingest_to_rag: bool = Field(default=False)


class McpFetchResponse(BaseModel):
    enabled: bool
    endpoint: str
    tool_name: str
    available_tools: list[str] = Field(default_factory=list)
    arguments_used: dict[str, Any] = Field(default_factory=dict)
    items: list[PkulawHit] = Field(default_factory=list)
    raw_payload: Any = None
    ingested_doc_id: UUID | None = None
    error: str = ""


class TraceStep(BaseModel):
    step: str
    title: str
    elapsed_ms: int
    detail: dict[str, Any] = Field(default_factory=dict)


class RetrieveResponse(BaseModel):
    query: str
    search_mode: str
    provider: str
    elapsed_ms: int
    traces: list[TraceStep]
    sources: list[SourceChunk]
    pkulaw_sources: list[PkulawHit] = Field(default_factory=list)
    # 002：多轮指代改写词、低分拒答标记、低分自动 MCP 兜底标记
    rewritten_query: str | None = None
    refused: bool = False
    mcp_fallback_triggered: bool = False
    # 007：多轮累积案情槽位
    case_slots: dict[str, str] = Field(default_factory=dict)
    # 013a：结构化案例/法条卡片（synthesis 时随 retrieval 帧推送）
    case_cards: list[CaseCard] = Field(default_factory=list)


class AskResponse(RetrieveResponse):
    answer: str


class EvalCaseCreate(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    expected_keyword: str = ""
    expected_answer: str = ""
    source_doc_id: UUID | None = None
    source_chunk_idx: int | None = None
    category: str = "manual"
    context_history: list[dict[str, str]] = Field(default_factory=list)


class EvalCaseUpdate(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    expected_keyword: str = ""
    expected_answer: str = ""
    category: str = "manual"
    context_history: list[dict[str, str]] = Field(default_factory=list)


class EvalCaseOut(BaseModel):
    id: UUID
    question: str
    expected_keyword: str
    expected_answer: str
    source_doc_id: UUID | None = None
    source_chunk_idx: int | None = None
    category: str
    context_history: list[dict[str, str]] = Field(default_factory=list)
    last_hit: bool | None = None
    last_rank: int | None = None
    last_score: float | None = None
    last_faithful: bool | None = None
    last_faithfulness_detail: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class EvalGenerateRequest(BaseModel):
    doc_id: UUID | None = None
    count: int = Field(default=6, ge=1, le=20)


class McpRawPostRequest(BaseModel):
    method: str = Field(default="tools/call", min_length=1, max_length=120)
    params: dict[str, Any] = Field(default_factory=dict)
    endpoint_url: str | None = None
    pkulaw_token: str | None = None
    session_id: str | None = None
    ingest_to_rag: bool = Field(default=False)
    doc_title: str = "pkulaw_cases"

class PagedDocumentsOut(BaseModel):
    items: list[DocumentOut] = Field(default_factory=list)
    total: int
    page: int
    page_size: int
