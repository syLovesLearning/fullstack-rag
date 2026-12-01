"""pytest 全局配置：Windows 上强制 SelectorEventLoop（psycopg 异步需要），并提供隔离测试库 fixture。"""
import asyncio
import os
from pathlib import Path
import sys

import psycopg
import pytest

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

_BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def event_loop():
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def test_pg_dsn() -> str:
    """支持 TEST_PG_DB 环境变量隔离多 Agent 并行测试库（默认 rag_db_test）。"""
    db_name = os.getenv("TEST_PG_DB", "rag_db_test").strip() or "rag_db_test"
    admin_dsn = os.getenv("TEST_ADMIN_DSN", "postgresql://postgres:postgres@127.0.0.1:5432/postgres")
    test_dsn = os.getenv("TEST_PG_DSN", f"postgresql://postgres:postgres@127.0.0.1:5432/{db_name}")
    sql = (_BACKEND / "scripts" / "init_db.sql").read_text(encoding="utf-8")
    try:
        with psycopg.connect(admin_dsn, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
            if cur.fetchone() is None:
                cur.execute(f'CREATE DATABASE "{db_name}"')
        lines = [ln for ln in sql.splitlines() if not ln.lstrip().startswith("--")]
        stmts = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
        with psycopg.connect(test_dsn, autocommit=True) as conn, conn.cursor() as cur:
            for st in stmts:
                cur.execute(st + ";")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PostgreSQL 不可用，跳过 PG 测试：{exc}")
    return test_dsn