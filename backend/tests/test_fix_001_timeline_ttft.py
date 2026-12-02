"""fix-001 问诊时间线与首字延迟 — 不可篡改考卷（TC-01 ~ TC-03）。

契约来源：docs/backlog/fix-001-qa-timeline-and-ttft.md 第 4 节。
- TC-01 改写真实耗时（非硬编码 0）
- TC-02 流式 TTFT 上报（done 帧与 trace.detail 一致）
- TC-03 回归与行数红线（全量回归由 `python scripts/verify.py` 在链路结尾验证）
"""

import asyncio
import json
from pathlib import Path
from uuid import uuid4

import pytest

from src.config import settings
from src.schemas.rag import AskRequest
from src.services import rag_service as rag_service_module
from src.services.rag_service import RagService
from src.services.rag_stream_service import stream_ask

BACKEND = Path(__file__).resolve().parents[1]
SRC_DIR = BACKEND / "src"


class _FakeEmbed:
    async def aget_query_embedding(self, query: str) -> list[float]:
        return [0.1] * 8


class _FakeRepo:
    async def search_vector(self, vec, limit, doc_ids=None):
        return [{
            "chunk_id": uuid4(), "doc_id": uuid4(), "file_name": "劳动法要点.md",
            "chunk_index": 0, "score": 0.8, "content": "经济补偿按工作年限每满一年支付一个月工资。",
        }]

    async def search_bm25(self, query, limit, doc_ids=None):
        return []

    async def search_law_chunks(self, q_vec, bm25_query, limit=3, doc_ids=None):
        return []

    async def search_cases_by_articles(self, patterns, limit, doc_ids=None):
        return []


def _service(http_client) -> RagService:
    return RagService(_FakeRepo(), _FakeEmbed(), http_client)


# ------------------------------ TC-01 ------------------------------

@pytest.mark.asyncio
async def test_tc01_rewrite_elapsed_is_measured(monkeypatch) -> None:
    async def _slow_rewrite(question: str, history, http_client):
        await asyncio.sleep(0.02)  # 模拟 20ms 改写
        return f"{question}（独立检索句）", True

    monkeypatch.setattr(rag_service_module, "rewrite_query", _slow_rewrite)
    svc = _service(object())
    res = await svc.retrieve(AskRequest(question="未签合同双倍工资", search_mode="vector"))

    step = next((s for s in res.traces if s.step == "0_query_rewrite"), None)
    assert step is not None
    assert step.elapsed_ms >= 15, f"改写耗时未真实记录：{step.elapsed_ms}"
    assert res.rewritten_query and "独立检索句" in res.rewritten_query


# ------------------------------ TC-02 ------------------------------

class _FakeStreamResp:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    def raise_for_status(self) -> None:
        return None

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class _FakeStreamCtx:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    async def __aenter__(self):
        return _FakeStreamResp(self._lines)

    async def __aexit__(self, *exc) -> bool:
        return False


class _FakeStreamHttp:
    def stream(self, *args, **kwargs) -> _FakeStreamCtx:
        return _FakeStreamCtx([
            'data: {"choices":[{"delta":{"content":"你"}}]}',
            "",
            'data: {"choices":[{"delta":{"content":"好"}}]}',
            "",
            "data: [DONE]",
        ])


def _parse_frames(frames: list[str]) -> list[tuple[str, dict]]:
    parsed: list[tuple[str, dict]] = []
    for frame in frames:
        lines = [ln for ln in frame.strip().splitlines() if ln.strip()]
        event = lines[0].split(":", 1)[1].strip()
        data = json.loads(lines[1].split(":", 1)[1].strip())
        parsed.append((event, data))
    return parsed


@pytest.mark.asyncio
async def test_tc02_stream_reports_ttft_and_gen_ms(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_mode", "llm")
    monkeypatch.setattr(settings, "llm_api_key", "sk-test-real")
    svc = _service(_FakeStreamHttp())

    frames: list[str] = []
    async for frame in stream_ask(svc, AskRequest(question="经济补偿怎么算", search_mode="vector")):
        frames.append(frame)

    parsed = _parse_frames(frames)
    events = [name for name, _ in parsed]
    assert events.count("delta") == 2 and events[-1] == "done"

    done = parsed[-1][1]
    assert isinstance(done.get("ttft_ms"), int) and done["ttft_ms"] >= 0
    assert isinstance(done.get("gen_ms"), int) and done["gen_ms"] >= 0
    assert done["trace"]["detail"]["ttft_ms"] == done["ttft_ms"]


# ------------------------------ TC-03 ------------------------------

def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def test_tc03_line_guards() -> None:
    # rag_service.py 专项上限 185；其余 backend 源码 <= 200（全量回归由 verify.py 覆盖）
    assert _line_count(SRC_DIR / "services" / "rag_service.py") <= 185
    offenders = [
        f"{p.relative_to(BACKEND)}={_line_count(p)}"
        for p in SRC_DIR.rglob("*.py")
        if _line_count(p) > 200
    ]
    assert not offenders, f"超 200 行红线: {offenders}"
