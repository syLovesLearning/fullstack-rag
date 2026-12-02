"""013a 结构化案例/法条卡片与 synthesis 全景归纳 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。"""

import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest

from src.config import settings
from src.schemas.rag import AskRequest, SourceChunk
from src.services.case_card_service import build_case_cards, format_cards_for_prompt
from src.services.rag_service import RagService
from src.services.rag_stream_service import stream_ask

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"

CASE_DOC_ID = uuid4()
LAW_DOC_ID = uuid4()

CASE_DOC = {
    "id": CASE_DOC_ID,
    "file_name": "(2021)京01民终1234号.md",
    "favor_party": "employee",
    "favor_reason": "用人单位未足额支付加班费",
    "claims": [],
    "outcomes": [],
    "case_detail": {"claim_items": [{
        "claim": "加班费差额", "key_fact": "考勤记录显示周末加班 12 天",
        "citation": "《劳动合同法》第47条", "outcome": "判决支付加班费差额 2.4 万元",
    }]},
}
LAW_DOC = {"id": LAW_DOC_ID, "file_name": "L01_劳动合同法.md", "favor_party": "unknown", "case_detail": {}}


class _FakeRepo:
    async def list_documents(self):
        return [CASE_DOC, LAW_DOC]

    async def search_vector(self, vec, limit, doc_ids=None):
        return [
            {"chunk_id": uuid4(), "doc_id": CASE_DOC_ID, "file_name": CASE_DOC["file_name"],
             "chunk_index": 0, "score": 0.9, "content": "法院认为：用人单位应支付加班费差额。"},
            {"chunk_id": uuid4(), "doc_id": CASE_DOC_ID, "file_name": CASE_DOC["file_name"],
             "chunk_index": 1, "score": 0.8, "content": "本院认为：考勤记录可作为加班事实依据。"},
            {"chunk_id": uuid4(), "doc_id": LAW_DOC_ID, "file_name": LAW_DOC["file_name"],
             "chunk_index": 0, "score": 0.7, "content": "[法条:第四十七条] 经济补偿按工作年限计算。"},
        ]

    async def search_bm25(self, query, limit, doc_ids=None):
        return []

    async def search_law_chunks(self, q_vec, bm25_query, limit=3, doc_ids=None):
        return []

    async def search_cases_by_articles(self, patterns, limit, doc_ids=None):
        return []


class _FakeEmbed:
    async def aget_query_embedding(self, query: str) -> list[float]:
        return [0.1] * 8


class _StreamResp:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    def raise_for_status(self) -> None:
        return None

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class _StreamCtx:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    async def __aenter__(self):
        return _StreamResp(self._lines)

    async def __aexit__(self, *exc) -> bool:
        return False


class _CapturingHttp:
    def __init__(self) -> None:
        self.llm_messages: list[dict[str, str]] = []

    def stream(self, *args, **kwargs):
        body = kwargs.get("json") or {}
        self.llm_messages = body.get("messages") or []
        return _StreamCtx([
            'data: {"choices":[{"delta":{"content":"按立场分组归纳如下"}}]}',
            "",
            "data: [DONE]",
        ])


def _sources() -> list[SourceChunk]:
    return [
        SourceChunk(chunk_id=uuid4(), doc_id=CASE_DOC_ID, file_name=CASE_DOC["file_name"],
                    chunk_index=0, score=0.9, content="法院认为：应支付加班费差额。"),
        SourceChunk(chunk_id=uuid4(), doc_id=CASE_DOC_ID, file_name=CASE_DOC["file_name"],
                    chunk_index=1, score=0.8, content="本院认为：考勤记录可作为依据。"),
        SourceChunk(chunk_id=uuid4(), doc_id=LAW_DOC_ID, file_name=LAW_DOC["file_name"],
                    chunk_index=0, score=0.7, content="[法条:第四十七条] 经济补偿按工作年限计算。"),
    ]


def _parse_frames(frames: list[str]) -> list[tuple[str, dict]]:
    parsed: list[tuple[str, dict]] = []
    for frame in frames:
        lines = [ln for ln in frame.strip().splitlines() if ln.strip()]
        parsed.append((lines[0].split(":", 1)[1].strip(), json.loads(lines[1].split(":", 1)[1].strip())))
    return parsed


# ------------------------------ TC-01 ------------------------------

@pytest.mark.asyncio
async def test_tc01_cards_dedup_and_fields() -> None:
    cards = await build_case_cards(_FakeRepo(), _sources(), limit=12)
    assert len(cards) == 2, f"TC-01 同一 doc_id 多切片应去重为 2 张卡片，实际 {len(cards)}"

    case_card = next(c for c in cards if c.card_type == "case")
    assert case_card.doc_id == CASE_DOC_ID, "TC-01 案例卡应归属真实案例文档"
    assert case_card.favor_party == "employee", "TC-01 案例卡应带 favor_party"
    assert case_card.citations and "第47条" in case_card.citations[0], "TC-01 案例卡应提取 citations"
    assert case_card.key_facts and "考勤记录" in case_card.key_facts[0], "TC-01 案例卡应提取 key_facts"
    assert case_card.outcomes and "2.4 万元" in case_card.outcomes[0], "TC-01 案例卡应提取 outcomes"

    law_card = next(c for c in cards if c.card_type == "law")
    assert law_card.doc_id == LAW_DOC_ID, "TC-01 法条切片应生成 law 卡"
    prompt = format_cards_for_prompt(cards)
    assert "[卡片1]" in prompt and "立场:employee" in prompt, "TC-01 Prompt 应含卡片编号与立场标记"


# ------------------------------ TC-02 ------------------------------

@pytest.mark.asyncio
async def test_tc02_synthesis_retrieval_and_prompt(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_mode", "llm")
    monkeypatch.setattr(settings, "llm_api_key", "sk-test-real")
    http = _CapturingHttp()
    svc = RagService(_FakeRepo(), _FakeEmbed(), http)

    frames: list[str] = []
    async for frame in stream_ask(svc, AskRequest(question="加班费怎么主张", search_mode="vector", answer_style="synthesis")):
        frames.append(frame)

    parsed = _parse_frames(frames)
    retrieval = next(data for name, data in parsed if name == "retrieval")
    assert retrieval["case_cards"], "TC-02 retrieval 帧应含非空 case_cards"
    assert len(retrieval["case_cards"]) == 2, "TC-02 卡片应去重为 2 张"

    system_content = next(m["content"] for m in http.llm_messages if m["role"] == "system")
    user_content = next(m["content"] for m in http.llm_messages if m["role"] == "user")
    assert "全景归纳" in system_content, "TC-02 应使用全景归纳 System Prompt"
    assert "[卡片1]" in user_content and "立场:" in user_content, "TC-02 Prompt 应注入结构化卡片清单"
    assert "[卡片1]" in user_content, "TC-02 Prompt 应包含卡片清单"


# ------------------------------ TC-03 ------------------------------

def test_tc03_line_guards() -> None:
    targets = (
        ("src/services/case_card_service.py", 130),
        ("src/schemas/rag.py", 200),
        ("src/services/rag_stream_service.py", 200),
    )
    for rel, cap in targets:
        lines = len((BACKEND / rel).read_text(encoding="utf-8").splitlines())
        assert lines <= cap, f"TC-03 {rel} 超出上限: {lines} > {cap}"
