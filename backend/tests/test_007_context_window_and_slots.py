"""007 相邻切片扩窗与多轮案情槽位 — 不可篡改考卷（TC-01 ~ TC-05）。

契约来源：docs/backlog/007-rag-adjacency-window-and-case-slots.md 第 4 节。
"""

from pathlib import Path
from uuid import UUID, uuid4

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.config import settings
from src.repositories.rag_repo import RagRepo
from src.schemas.rag import AskRequest, SourceChunk
from src.services.rag_context_builder import expand_sources_window
from src.services.rag_service import RagService

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5432/postgres"
TEST_DSN = "postgresql://postgres:postgres@127.0.0.1:5432/rag_db_test"


class _FakeAdjRepo:
    def __init__(self, adj: dict[tuple[UUID, int], str]) -> None:
        self._adj = adj
        self.called_pairs: list[tuple[UUID, int]] = []

    async def fetch_adjacent_chunks(self, pairs: list[tuple[UUID, int]]) -> dict[tuple[UUID, int], str]:
        self.called_pairs = list(pairs)
        return {k: v for k, v in self._adj.items() if k in pairs}


# ------------------------------ TC-01 ------------------------------

@pytest.mark.asyncio
async def test_tc01_adjacent_window_expansion() -> None:
    doc_id = uuid4()
    src = SourceChunk(
        chunk_id=uuid4(), doc_id=doc_id, file_name="L01_劳动合同法.md",
        chunk_index=5, score=0.9, content="【当前第5块】第四十七条正文",
    )
    repo = _FakeAdjRepo({
        (doc_id, 4): "【前第4块末尾】前文铺垫",
        (doc_id, 6): "【后第6块开头】但书例外条款",
    })
    out, detail = await expand_sources_window(repo, [src], True)
    assert detail["expanded_count"] == 1
    assert out[0].content == "【当前第5块】第四十七条正文"
    assert out[0].context_text is not None
    assert "【前第4块末尾】" in out[0].context_text
    assert "【当前第5块】第四十七条正文" in out[0].context_text
    assert "【后第6块开头】" in out[0].context_text


# ------------------------------ TC-02 ------------------------------

@pytest.mark.asyncio
async def test_tc02_head_boundary_no_negative_index() -> None:
    doc_id = uuid4()
    src = SourceChunk(
        chunk_id=uuid4(), doc_id=doc_id, file_name="L01_劳动合同法.md",
        chunk_index=0, score=0.9, content="【首块第0块】总则第一条",
    )
    repo = _FakeAdjRepo({(doc_id, 1): "【后第1块】第二条适用范围"})
    out, _ = await expand_sources_window(repo, [src], True)
    assert all(idx >= 0 for _, idx in repo.called_pairs)
    assert (doc_id, -1) not in repo.called_pairs
    assert out[0].context_text is not None
    assert "【首块第0块】总则第一条" in out[0].context_text
    assert "【后第1块】第二条适用范围" in out[0].context_text


# ------------------------------ TC-03 ------------------------------

class _MiniEmbed:
    async def aget_query_embedding(self, q: str) -> list[float]:
        return [1.0] + [0.0] * 1023


class _MiniSlotRepo:
    def __init__(self, doc_id: UUID) -> None:
        self._doc_id = doc_id

    async def search_vector(self, vec, limit, doc_ids=None):
        return [{"chunk_id": uuid4(), "doc_id": self._doc_id, "file_name": "L01_劳动合同法.md", "chunk_index": 1, "score": 0.9, "content": "第四十七条 经济补偿标准"}]

    async def search_bm25(self, q, limit, doc_ids=None):
        return []

    async def search_law_chunks(self, vec, q, limit=3, doc_ids=None):
        return []

    async def search_cases_by_articles(self, patterns, limit, doc_ids=None):
        return []

    async def fetch_adjacent_chunks(self, pairs):
        return {(self._doc_id, 0): "前块内容", (self._doc_id, 2): "后块内容"}


class _CapturingLlmHttp:
    def __init__(self) -> None:
        self.user_prompt = ""

    async def post(self, url, **kwargs):
        msgs = kwargs.get("json", {}).get("messages", [])
        if msgs:
            self.user_prompt = str(msgs[-1].get("content", ""))
        req = httpx.Request("POST", url)
        return httpx.Response(200, request=req, json={"choices": [{"message": {"content": "1. 违法解除赔偿金为2N [1]。"}}]})


@pytest.mark.asyncio
async def test_tc03_case_slots_and_prompt_injection(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_mode", "llm")
    monkeypatch.setattr(settings, "llm_api_key", "test-valid-key")
    http = _CapturingLlmHttp()
    svc = RagService(_MiniSlotRepo(uuid4()), _MiniEmbed(), http)
    res = await svc.ask(AskRequest(
        question="月薪8000违法辞退赔多少",
        history=[{"role": "user", "content": "我在公司干了3年"}, {"role": "assistant", "content": "请补充月薪与解除原因"}],
        search_mode="vector", top_k=3, enable_context_window=True,
    ))
    assert res.case_slots.get("tenure") == "3年"
    assert res.case_slots.get("salary") == "8000"
    assert res.case_slots.get("termination_reason") == "违法辞退"
    assert "[已确认案情背景]" in http.user_prompt
    assert "3年" in http.user_prompt and "8000" in http.user_prompt
    assert any(t.step == "4.2_context_window" for t in res.traces)


# ------------------------------ TC-04 ------------------------------

@pytest.fixture
def test_dsn_007() -> str:
    sql = (BACKEND / "scripts" / "init_db.sql").read_text(encoding="utf-8")
    try:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = 'rag_db_test'")
            if cur.fetchone() is None:
                cur.execute('CREATE DATABASE "rag_db_test"')
        lines = [ln for ln in sql.splitlines() if not ln.lstrip().startswith("--")]
        stmts = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
        with psycopg.connect(TEST_DSN, autocommit=True) as conn, conn.cursor() as cur:
            for st in stmts:
                cur.execute(st + ";")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PostgreSQL 不可用，跳过 TC-04：{exc}")
    return TEST_DSN


@pytest.mark.asyncio
async def test_tc04_pg_fetch_adjacent_chunks(test_dsn_007) -> None:
    pool = AsyncConnectionPool(conninfo=test_dsn_007, min_size=1, max_size=5, open=False, kwargs={"row_factory": dict_row})
    await pool.open()
    repo = RagRepo(pool)
    vec = [1.0] + [0.0] * 1023
    try:
        doc = await repo.create_document("L01_劳动合同法.md", "hash-007-adj", 100, None)
        await repo.insert_chunks_batch(doc["id"], [
            (0, "第0块：前情提要", vec),
            (1, "第1块：核心法条", vec),
            (2, "第2块：但书例外", vec),
        ])
        await repo.update_status(doc["id"], "READY")
        adj = await repo.fetch_adjacent_chunks([(doc["id"], -1), (doc["id"], 0), (doc["id"], 2)])
        assert (doc["id"], -1) not in adj
        assert adj[(doc["id"], 0)] == "第0块：前情提要"
        assert adj[(doc["id"], 2)] == "第2块：但书例外"
    finally:
        async with pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("TRUNCATE rag_eval_cases, rag_chunks, rag_documents, users CASCADE;")
        await pool.close()


# ------------------------------ TC-05 ------------------------------

def test_tc05_line_guard_007() -> None:
    rag_svc_lines = len((BACKEND / "src" / "services" / "rag_service.py").read_text(encoding="utf-8").splitlines())
    assert rag_svc_lines <= 185, f"rag_service.py 超 185 行红线: {rag_svc_lines}"
    for p in (BACKEND / "src").rglob("*.py"):
        n = len(p.read_text(encoding="utf-8").splitlines())
        assert n <= 200, f"{p.relative_to(ROOT)} 超 200 行: {n}"
