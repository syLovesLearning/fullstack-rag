"""009 前后端闭环与忠实度评测门禁 — 不可篡改考卷（TC-01 ~ TC-05）。

契约来源：docs/backlog/009-agentic-ui-controls-and-faithfulness-evals.md 第 4 节。
"""

import subprocess
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.api.deps import create_access_token, get_eval_repo
from src.main import app
from src.repositories.eval_repo import EvalRepo
from src.repositories.rag_repo import RagRepo
from src.schemas.auth import AuthContext
from src.schemas.rag import SourceChunk
from src.services.eval_service import EvalService

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
ADMIN_DSN = "postgresql://postgres:postgres@127.0.0.1:5432/postgres"
TEST_DSN = "postgresql://postgres:postgres@127.0.0.1:5432/rag_db_test"


@pytest.fixture
def test_dsn_009() -> str:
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
        pytest.skip(f"PostgreSQL 不可用，跳过 PG 测试：{exc}")
    return TEST_DSN


class _FakeRagForEval:
    def __init__(self, answer: str = "") -> None:
        self.last_histories: list[list[dict[str, str]]] = []
        self._answer = answer

    async def retrieve(self, req):
        self.last_histories.append(list(req.history))
        src = SourceChunk(
            chunk_id=uuid4(), doc_id=uuid4(), file_name="L01_劳动合同法.md",
            chunk_index=0, score=0.9, content="第四十七条 经济补偿按工作年限计算。",
        )
        return SimpleNamespace(sources=[src])

    async def ask(self, req):
        self.last_histories.append(list(req.history))
        src = SourceChunk(
            chunk_id=uuid4(), doc_id=uuid4(), file_name="L01_劳动合同法.md",
            chunk_index=0, score=0.9, content="第四十七条 经济补偿按工作年限计算。",
        )
        return SimpleNamespace(sources=[src], answer=self._answer)


# ------------------------------ TC-01 ------------------------------

@pytest.mark.asyncio
async def test_tc01_eval_context_history_persist_and_replay(test_dsn_009) -> None:
    pool = AsyncConnectionPool(conninfo=test_dsn_009, min_size=1, max_size=5, open=False, kwargs={"row_factory": dict_row})
    await pool.open()
    eval_repo = EvalRepo(pool)
    rag_repo = RagRepo(pool)
    fake_rag = _FakeRagForEval()
    try:
        hist = [{"role": "user", "content": "我在公司干了3年"}]
        row = await eval_repo.create_case("赔多少？", "第四十七条", "", context_history=hist)
        assert row["context_history"] == hist
        res = await EvalService(eval_repo, rag_repo, fake_rag, None).run_all()
        assert res["hits"] == 1 and fake_rag.last_histories[0] == hist
    finally:
        async with pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("TRUNCATE rag_eval_cases, rag_chunks, rag_documents, users CASCADE;")
        await pool.close()


# ------------------------------ TC-02 ------------------------------

@pytest.mark.asyncio
async def test_tc02_eval_faithfulness_persists_to_db(test_dsn_009) -> None:
    pool = AsyncConnectionPool(conninfo=test_dsn_009, min_size=1, max_size=5, open=False, kwargs={"row_factory": dict_row})
    await pool.open()
    eval_repo = EvalRepo(pool)
    rag_repo = RagRepo(pool)
    fake_rag = _FakeRagForEval(answer="依据《劳动合同法》第99条 [9] 赔偿。")
    try:
        await eval_repo.create_case("经济补偿怎么算", "第四十七条", "")
        res = await EvalService(eval_repo, rag_repo, fake_rag, None).run_all(with_faithfulness=True)
        assert res["faithful_count"] == 0 and res["faithfulness_rate"] == 0.0
        listed = await eval_repo.list_cases()
        assert listed[0]["last_faithful"] is False
        assert 9 in listed[0]["last_faithfulness_detail"]["oob_citations"]
    finally:
        async with pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("TRUNCATE rag_eval_cases, rag_chunks, rag_documents, users CASCADE;")
        await pool.close()


# ------------------------------ TC-03 ------------------------------

def test_tc03_readonly_cannot_mutate_eval_cases() -> None:
    class _StubRepo:
        pass

    app.dependency_overrides[get_eval_repo] = lambda: _StubRepo()
    token = create_access_token(AuthContext(user_id=uuid4(), username="ro", role="readonly", groups=["public"]))
    headers = {"Authorization": f"Bearer {token}"}
    try:
        with TestClient(app) as client:
            r1 = client.post("/api/v1/rag/eval/cases", headers=headers, json={"question": "q", "context_history": [{"role": "user", "content": "hi"}]})
            r2 = client.put(f"/api/v1/rag/eval/cases/{uuid4()}", headers=headers, json={"question": "q"})
            assert r1.status_code == 403 and r2.status_code == 403
    finally:
        app.dependency_overrides.clear()


# ------------------------------ TC-04 & TC-05 ------------------------------

def test_tc04_tc05_frontend_build_and_line_guard_009() -> None:
    build = subprocess.run("pnpm type-check && pnpm build", cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8", timeout=300, shell=True)
    assert build.returncode == 0, f"前端构建/类型检查失败:\n{build.stdout}\n{build.stderr}"
    for base, globs in ((FRONTEND / "src", ("*.vue", "*.ts")), (BACKEND / "src", ("*.py",))):
        for g in globs:
            for p in base.rglob(g):
                n = len(p.read_text(encoding="utf-8").splitlines())
                assert n <= 200, f"{p.relative_to(ROOT)} 超 200 行: {n}"
