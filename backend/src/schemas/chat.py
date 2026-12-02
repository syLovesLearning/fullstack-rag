"""012a 多轮会话持久化 Pydantic 模型（线程 / 消息）。"""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ChatMessageCreate(BaseModel):
    mode: str = "ask"
    question: str
    answer: str = ""
    meta_info: str = ""
    elapsed_ms: int = 0
    ttft_ms: int | None = None
    rewritten_query: str | None = None
    refused: bool = False
    mcp_fallback: bool = False
    traces: list[Any] = Field(default_factory=list)
    sources: list[Any] = Field(default_factory=list)
    pkulaw_sources: list[Any] = Field(default_factory=list)


class ChatMessageOut(ChatMessageCreate):
    id: UUID
    thread_id: UUID
    created_at: datetime


class ChatThreadCreate(BaseModel):
    title: str = "新会话"


class ChatThreadOut(BaseModel):
    id: UUID
    user_id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[ChatMessageOut] = Field(default_factory=list)
