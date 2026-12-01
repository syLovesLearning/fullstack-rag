"""仓库层集成测试（使用独立 rag_db_test；PostgreSQL 不可用时自动跳过）。"""
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.repositories.eval_repo import EvalRepo
from src.repositories.rag_repo import RagRepo
from src.repositories.user_repo import UserRepo
from src.infra.tokenizer import tokenize_for_bm25

BACKEND = Path(__file__).resolve().parents[1]
TEST_DB = "rag_db_test"
ADMIN_DSN = "postgresql://postgres:postgres@localhost:5432/postgres"
TEST_DSN = f"postgresql://postgres:postgres@localhost:5432/{TEST_DB}"


@pytest.fixture(scope="session")
def test_dsn():
    sql = (BACKEND / "scripts" / "init_db.sql").read_text(encoding="utf-8")
    try:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (TEST_DB,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{TEST_DB}"')
        stmts = [s.strip() for s in "\n".join([ln for ln in sql.splitlines() if not ln.lstrip().startswith("--")]).split(";") if s.strip()]
        with psycopg.connect(TEST_DSN, autocommit=True) as conn, conn.cursor() as cur:
            for st in stmts:
                cur.execute(st + ";")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PostgreSQL 不可用，跳过仓库层集成测试：{exc}")
    return TEST_DSN


async def _fresh_pool(dsn: str) -> AsyncConnectionPool:
    pool = AsyncConnectionPool(conninfo=dsn, min_size=1, max_size=5, open=False, kwargs={"row_factory": dict_row})
    await pool.open()
    return pool


async def _truncate(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as conn, conn.cursor() as cur:
        for t in ("rag_eval_cases", "rag_chunks", "rag_documents", "users"):
            await cur.execute(f"TRUNCATE {t} CASCADE")


def _vec(dim: int = 1024, one_idx: int = 0) -> list[float]:
    v = [0.0] * dim
    v[one_idx] = 1.0
    return v


@pytest.mark.asyncio
async def test_user_repo_dev_user_idempotent(test_dsn):
    pool = await _fresh_pool(test_dsn)
    try:
        await _truncate(pool)
        repo = UserRepo(pool)
        a = await repo.get_or_create_dev_user("dev")
        b = await repo.get_or_create_dev_user("dev", role="user")
        assert a["id"] == b["id"]
        assert b["role"] == "user"
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_user_repo_register_and_login(test_dsn):
    pool = await _fresh_pool(test_dsn)
    try:
        await _truncate(pool)
        repo = UserRepo(pool)
        assert (await repo.register_user("alice", "secret123", "user", ["public"])) is not None
        ok = await repo.verify_login("alice", "secret123")
        assert ok is not None and ok["username"] == "alice"
        assert (await repo.verify_login("alice", "wrong")) is None
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_rag_repo_document_dedup(test_dsn):
    pool = await _fresh_pool(test_dsn)
    try:
        await _truncate(pool)
        repo = RagRepo(pool)
        await repo.create_document("a.md", "samehash", 10, None)
        assert (await repo.get_by_hash("samehash")) is not None
        assert len([d for d in await repo.list_documents() if d["file_name"] == "a.md"]) == 1
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_rag_repo_chunks_and_search(test_dsn):
    pool = await _fresh_pool(test_dsn)
    try:
        await _truncate(pool)
        repo = RagRepo(pool)
        doc = await repo.create_document("law.md", "h1", 10, None)
        await repo.insert_chunks_batch(doc["id"], [
            (0, "经济补偿 第四十七条 每满一年支付一个月工资", _vec(one_idx=0)),
            (1, "经济性裁员 第四十一条 二十人以上", _vec(one_idx=1)),
        ])
        await repo.update_status(doc["id"], "READY")
        assert len(await repo.list_chunks(doc["id"])) == 2

        tokens = " | ".join(dict.fromkeys(tokenize_for_bm25("经济补偿").split()))
        hits = await repo.search_bm25(tokens, 10)
        assert any("经济补偿" in h["content"] for h in hits)

        vhits = await repo.search_vector(_vec(one_idx=0), 10)
        assert vhits[0]["chunk_index"] == 0
    finally:
        await pool.close()


@pytest.mark.asyncio
async def test_eval_repo_crud(test_dsn):
    pool = await _fresh_pool(test_dsn)
    try:
        await _truncate(pool)
        repo = EvalRepo(pool)
        case = await repo.create_case("q?", "kw", "ans", category="manual")
        assert any(x["question"] == "q?" for x in await repo.list_cases())
        await repo.update_eval_result(case["id"], True, 1, 0.99)
        row = next(x for x in await repo.list_cases() if x["question"] == "q?")
        assert row["last_hit"] is True and row["last_rank"] == 1
        assert await repo.delete_case(case["id"]) is True
    finally:
        await pool.close()