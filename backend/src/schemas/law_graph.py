"""004/005 法条→案例关联图谱与完整法条正文 Pydantic 模型。"""

from uuid import UUID

from pydantic import BaseModel, Field


class FavorStats(BaseModel):
    employee: int = 0
    employer: int = 0
    partial: int = 0
    unknown: int = 0


class LawNode(BaseModel):
    law_id: str
    law_name: str
    article: str
    label: str
    case_count: int
    favor_stats: FavorStats = Field(default_factory=FavorStats)
    full_text: str = ""
    source_file: str = ""
    source_chunk_index: int | None = None


class CaseNode(BaseModel):
    doc_id: UUID
    file_name: str
    favor_party: str = "unknown"
    favor_reason: str = ""
    claims: list[str] = Field(default_factory=list)
    outcomes: list[str] = Field(default_factory=list)
    claim_items: list[dict] = Field(default_factory=list)
    linked_law_ids: list[str] = Field(default_factory=list)


class LawCaseEdge(BaseModel):
    law_id: str
    doc_id: UUID
    citations: list[str] = Field(default_factory=list)


class LawGraphResponse(BaseModel):
    laws: list[LawNode] = Field(default_factory=list)
    cases: list[CaseNode] = Field(default_factory=list)
    edges: list[LawCaseEdge] = Field(default_factory=list)
