"""012a 会话线程与消息持久化 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。

- TC-01 建线程与消息落库：默认标题自动更新为问题前 24 字，list_threads 返回线程及消息
- TC-02 跨用户隔离：B 操作 A 的线程均失败，A 数据完好
- TC-03 级联删除与行数红线：删除线程后消息级联清除；chat.py / chat_repo.py 行数上限
"""

from pathlib import Path
from uuid import UUID

import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.repositories.chat_repo import ChatRepo

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
LONG_QUESTION = "未签订书面劳动合同的双倍工资赔偿标准如何计算以及最多可以主张多少个月"


async def _pool(dsn: str) -> AsyncConnectionPool:
    pool = AsyncConnectionPool(
        conninfo=dsn, min_size=1, max_size=4, open=False, kwargs={"row_factory": dict_row}
    )
    await pool.open()
    return pool


async def _clean(pool: AsyncConnectionPool) -> None:
    async with pool.connection() as conn, conn.cursor() as cur:
        for table in ("chat_messages", "chat_threads", "rag_eval_cases", "rag_chunks", "rag_documents", "users"):
            await cur.execute(f"TRUNCATE {table} CASCADE")


async def _mk_user(pool: AsyncConnectionPool, username: str) -> UUID:
    async with pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "INSERT INTO users (username, password_hash) VALUES (%s, %s) RETURNING id;",
            (username, "test-hash"),
        )
        row = await cur.fetchone()
        assert row is not None
        return row["id"]


# ------------------------------ TC-01 ------------------------------

@pytest.mark.asyncio
async def test_tc01_create_thread_and_message_autotitle(test_pg_dsn):
    pool = await _pool(test_pg_dsn)
    try:
        await _clean(pool)
        user_a = await _mk_user(pool, "012a_user_a")
        repo = ChatRepo(pool)

        thread = await repo.create_thread(user_a)
        assert thread["title"] == "新会话", "TC-01 初始标题应为默认值「新会话」"

        message = await repo.add_message(thread["id"], user_a, {
            "mode": "ask", "question": LONG_QUESTION, "answer": "双倍工资差额最多 11 个月",
            "elapsed_ms": 12, "ttft_ms": 5,
        })
        assert message is not None and message["question"] == LONG_QUESTION, "TC-01 消息应成功落库"

        got = await repo.get_thread(thread["id"], user_a)
        assert got is not None, "TC-01 get_thread 应返回本人线程"
        assert got["title"] == LONG_QUESTION[:24], "TC-01 默认标题应自动更新为问题前 24 字"

        threads = await repo.list_threads(user_a)
        assert len(threads) == 1, "TC-01 list_threads 应仅返回该用户 1 个线程"
        assert threads[0]["messages"][0]["question"] == LONG_QUESTION, "TC-01 线程应附带最近消息"
    finally:
        await pool.close()


# ------------------------------ TC-02 ------------------------------

@pytest.mark.asyncio
async def test_tc02_cross_user_isolation(test_pg_dsn):
    pool = await _pool(test_pg_dsn)
    try:
        await _clean(pool)
        user_a = await _mk_user(pool, "012a_user_a")
        user_b = await _mk_user(pool, "012a_user_b")
        repo = ChatRepo(pool)
        thread = await repo.create_thread(user_a, title="自定义标题")
        await repo.add_message(thread["id"], user_a, {"question": "A 的私有问题"})

        assert await repo.get_thread(thread["id"], user_b) is None, "TC-02 跨用户 get_thread 必须返回 None"
        assert await repo.add_message(thread["id"], user_b, {"question": "B 越权写入"}) is None, "TC-02 跨用户 add_message 必须返回 None"
        assert await repo.delete_thread(thread["id"], user_b) is False, "TC-02 跨用户 delete_thread 必须返回 False"

        still = await repo.get_thread(thread["id"], user_a)
        assert still is not None, "TC-02 用户 A 的线程应完好"
        assert len(still["messages"]) == 1, "TC-02 用户 A 的消息数应保持 1 条"
    finally:
        await pool.close()


# ------------------------------ TC-03 ------------------------------

@pytest.mark.asyncio
async def test_tc03_cascade_delete_and_line_guards(test_pg_dsn):
    pool = await _pool(test_pg_dsn)
    try:
        await _clean(pool)
        user_a = await _mk_user(pool, "012a_user_a")
        repo = ChatRepo(pool)
        thread = await repo.create_thread(user_a)
        await repo.add_message(thread["id"], user_a, {"question": "待级联删除的问题"})

        assert await repo.delete_thread(thread["id"], user_a) is True, "TC-03 本人删除线程应成功"
        async with pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                "SELECT count(*) AS n FROM chat_messages WHERE thread_id = %s;", (thread["id"],)
            )
            row = await cur.fetchone()
            assert row is not None and row["n"] == 0, "TC-03 chat_messages 应随线程级联删除"
    finally:
        await pool.close()

    for rel, cap in (("src/schemas/chat.py", 70), ("src/repositories/chat_repo.py", 140)):
        lines = len((BACKEND / rel).read_text(encoding="utf-8").splitlines())
        assert lines <= cap, f"TC-03 {rel} 超出微单上限: {lines} > {cap}"
