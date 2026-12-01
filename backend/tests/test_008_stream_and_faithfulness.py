"""008 SSE 流式问答与上下文忠实度评测 — 不可篡改考卷（TC-01 ~ TC-04）。

契约来源：docs/backlog/008-sse-streaming-and-context-evals.md 第 4 节。
"""

import json
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from src.api.deps import create_access_token, get_rag_service
from src.config import settings
from src.main import app
from src.schemas.auth import AuthContext
from src.schemas.rag import SourceChunk
from src.services.eval_service import EvalService
from src.services.rag_service import RagService

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"


class _FakeEmbed:
    async def aget_query_embedding(self, q: str) -> list[float]:
        return [1.0] + [0.0] * 1023


class _FakeRepo:
    def __init__(self, score: float = 0.9) -> None:
        self._score = score

    async def search_vector(self, vec, limit, doc_ids=None):
        return [{
            "chunk_id": uuid4(), "doc_id": uuid4(), "file_name": "L01_劳动合同法.md",
            "chunk_index": 0, "score": self._score, "content": "第四十七条 经济补偿按工作年限计算。",
        }]

    async def search_bm25(self, q, limit, doc_ids=None):
        return []

    async def search_law_chunks(self, vec, q, limit=3, doc_ids=None):
        return []

    async def search_cases_by_articles(self, patterns, limit, doc_ids=None):
        return []


class _FakeStreamResp:
    def __init__(self, lines: list[str]) -> None:
        self._lines = lines

    def raise_for_status(self) -> None:
        return None

    async def aiter_lines(self):
        for ln in self._lines:
            yield ln


class _FakeStreamHttp:
    def __init__(self, chunks: list[str]) -> None:
        self._chunks = chunks
        self.stream_called = False

    @asynccontextmanager
    async def stream(self, method, url, **kwargs):
        self.stream_called = True
        lines = [
            f'data: {json.dumps({"choices": [{"delta": {"content": c}}]}, ensure_ascii=False)}'
            for c in self._chunks
        ] + ["data: [DONE]"]
        yield _FakeStreamResp(lines)


def _parse_sse(raw: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    for block in raw.strip().split("\n\n"):
        ev = "message"
        data = "{}"
        for line in block.splitlines():
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:"):
                data = line[5:].strip()
        events.append((ev, json.loads(data)))
    return events


# ------------------------------ TC-01 ------------------------------

def test_tc01_sse_stream_order_and_deltas(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_mode", "llm")
    monkeypatch.setattr(settings, "llm_api_key", "test-valid-key")
    http = _FakeStreamHttp(["每满一年", "支付一个月工资 [1]。"])
    svc = RagService(_FakeRepo(0.9), _FakeEmbed(), http)
    app.dependency_overrides[get_rag_service] = lambda: svc
    token = create_access_token(AuthContext(user_id=uuid4(), username="tester", role="user", groups=["public"]))
    try:
        with TestClient(app) as client:
            resp = client.post(
                "/api/v1/rag/ask/stream",
                headers={"Authorization": f"Bearer {token}"},
                json={"question": "经济补偿怎么算", "search_mode": "vector", "top_k": 3},
            )
            assert resp.status_code == 200
            events = _parse_sse(resp.text)
            assert events[0][0] == "retrieval"
            deltas = [d["content"] for ev, d in events if ev == "delta"]
            assert len(deltas) >= 1
            assert "".join(deltas) == "每满一年支付一个月工资 [1]。"
            assert events[-1][0] == "done"
    finally:
        app.dependency_overrides.clear()


# ------------------------------ TC-02 ------------------------------

def test_tc02_sse_refusal_short_circuits_llm(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_mode", "llm")
    monkeypatch.setattr(settings, "llm_api_key", "test-valid-key")
    http = _FakeStreamHttp(["不应被调用"])
    svc = RagService(_FakeRepo(0.2), _FakeEmbed(), http)
    app.dependency_overrides[get_rag_service] = lambda: svc
    token = create_access_token(AuthContext(user_id=uuid4(), username="tester", role="user", groups=["public"]))
    try:
        with TestClient(app) as client:
            resp = client.post(
                "/api/v1/rag/ask/stream",
                headers={"Authorization": f"Bearer {token}"},
                json={"question": "无关问题", "search_mode": "vector", "top_k": 3, "min_score": 0.95},
            )
            assert resp.status_code == 200
            assert http.stream_called is False
            events = _parse_sse(resp.text)
            assert events[0][0] == "retrieval" and events[0][1]["refused"] is True
            deltas = "".join(d["content"] for ev, d in events if ev == "delta")
            assert "未在本地知识库中检索到足够相关" in deltas
            assert events[-1][0] == "done"
    finally:
        app.dependency_overrides.clear()


# ------------------------------ TC-03 ------------------------------

def test_tc03_faithfulness_detects_hallucinated_law_and_oob_citation() -> None:
    src = SourceChunk(
        chunk_id=uuid4(), doc_id=uuid4(), file_name="L01_劳动合同法.md",
        chunk_index=0, score=0.9, content="第四十七条 经济补偿按劳动者在本单位工作的年限计算。",
    )
    ok_res = EvalService.check_faithfulness("依据《劳动合同法》第四十七条 [1] 支付经济补偿。", [src])
    assert ok_res["faithfulness_ok"] is True

    bad_law = EvalService.check_faithfulness("依据《劳动合同法》第99条 [1] 处理。", [src])
    assert bad_law["faithfulness_ok"] is False
    assert any("99" in x or "九十九" in x for x in bad_law["hallucinated_articles"])

    bad_cite = EvalService.check_faithfulness("依据第四十七条 [9] 处理。", [src])
    assert bad_cite["faithfulness_ok"] is False
    assert 9 in bad_cite["oob_citations"]


# ------------------------------ TC-04 ------------------------------

def test_tc04_line_guard_and_frontend_build_008() -> None:
    build = subprocess.run("pnpm build", cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8", timeout=300, shell=True)
    assert build.returncode == 0, f"pnpm build 失败: {build.stderr}"
    for base, globs in ((FRONTEND / "src", ("*.vue", "*.ts")), (ROOT / "backend" / "src", ("*.py",))):
        for g in globs:
            for p in base.rglob(g):
                n = len(p.read_text(encoding="utf-8").splitlines())
                assert n <= 200, f"{p.relative_to(ROOT)} 超 200 行: {n}"
