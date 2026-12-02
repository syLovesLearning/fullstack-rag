"""012a 会话线程与消息数据仓库（按 user_id 严格隔离）。"""

import json
from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

_THREAD_COLS = "id, user_id, title, created_at, updated_at"
_MSG_COLS = (
    "id, thread_id, mode, question, answer, meta_info, elapsed_ms, ttft_ms, "
    "rewritten_query, refused, mcp_fallback, traces, sources, pkulaw_sources, created_at"
)
_AUTO_TITLES = ("新会话", "默认咨询会话")


class ChatRepo:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def _recent_messages(self, cur, thread_id: UUID, limit: int) -> list[dict[str, Any]]:
        sql = f"""
            SELECT {_MSG_COLS} FROM chat_messages
            WHERE thread_id = %s ORDER BY created_at DESC LIMIT %s;
        """
        await cur.execute(sql, (thread_id, limit))
        return [dict(r) for r in await cur.fetchall()]

    async def list_threads(self, user_id: UUID, limit: int = 10) -> list[dict[str, Any]]:
        sql = f"""
            SELECT {_THREAD_COLS} FROM chat_threads
            WHERE user_id = %s ORDER BY updated_at DESC LIMIT %s;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (user_id, limit))
            threads = [dict(r) for r in await cur.fetchall()]
            for thread in threads:
                thread["messages"] = await self._recent_messages(cur, thread["id"], 20)
            return threads

    async def create_thread(self, user_id: UUID, title: str = "新会话") -> dict[str, Any]:
        sql = f"""
            INSERT INTO chat_threads (user_id, title) VALUES (%s, %s)
            RETURNING {_THREAD_COLS};
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (user_id, title))
            row = await cur.fetchone()
            assert row is not None
            thread = dict(row)
            thread["messages"] = []
            return thread

    async def get_thread(
        self, thread_id: UUID, user_id: UUID, msg_limit: int = 20
    ) -> dict[str, Any] | None:
        sql = f"SELECT {_THREAD_COLS} FROM chat_threads WHERE id = %s AND user_id = %s;"
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (thread_id, user_id))
            row = await cur.fetchone()
            if not row:
                return None
            thread = dict(row)
            thread["messages"] = await self._recent_messages(cur, thread_id, msg_limit)
            return thread

    async def add_message(
        self, thread_id: UUID, user_id: UUID, data: dict[str, Any]
    ) -> dict[str, Any] | None:
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                "SELECT title FROM chat_threads WHERE id = %s AND user_id = %s FOR UPDATE;",
                (thread_id, user_id),
            )
            thread_row = await cur.fetchone()
            if not thread_row:
                return None
            sql = f"""
                INSERT INTO chat_messages (
                    thread_id, mode, question, answer, meta_info, elapsed_ms, ttft_ms,
                    rewritten_query, refused, mcp_fallback, traces, sources, pkulaw_sources
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb)
                RETURNING {_MSG_COLS};
            """
            params = (
                thread_id, str(data.get("mode", "ask")), str(data["question"]),
                str(data.get("answer", "")), str(data.get("meta_info", "")),
                int(data.get("elapsed_ms", 0)), data.get("ttft_ms"), data.get("rewritten_query"),
                bool(data.get("refused", False)), bool(data.get("mcp_fallback", False)),
                json.dumps(data.get("traces") or [], ensure_ascii=False),
                json.dumps(data.get("sources") or [], ensure_ascii=False),
                json.dumps(data.get("pkulaw_sources") or [], ensure_ascii=False),
            )
            await cur.execute(sql, params)
            row = await cur.fetchone()
            assert row is not None
            question = str(data.get("question") or "")
            if str(thread_row["title"]) in _AUTO_TITLES and question:
                await cur.execute(
                    "UPDATE chat_threads SET title = %s, updated_at = NOW() WHERE id = %s;",
                    (question[:24], thread_id),
                )
            else:
                await cur.execute(
                    "UPDATE chat_threads SET updated_at = NOW() WHERE id = %s;", (thread_id,)
                )
            return dict(row)

    async def delete_thread(self, thread_id: UUID, user_id: UUID) -> bool:
        sql = "DELETE FROM chat_threads WHERE id = %s AND user_id = %s;"
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (thread_id, user_id))
            return cur.rowcount > 0
