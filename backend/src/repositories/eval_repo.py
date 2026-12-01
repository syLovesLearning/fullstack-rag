"""RAG 测试集与评测结果数据仓库。"""

import json
from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

_EVAL_COLS = (
    "id, question, expected_keyword, expected_answer, source_doc_id, source_chunk_idx, "
    "category, context_history, last_hit, last_rank, last_score, last_faithful, last_faithfulness_detail, created_at"
)


class EvalRepo:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def list_cases(self) -> list[dict[str, Any]]:
        sql = f"SELECT {_EVAL_COLS} FROM rag_eval_cases ORDER BY created_at DESC;"
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql)
            return [dict(r) for r in await cur.fetchall()]

    async def create_case(
        self, question: str, expected_keyword: str, expected_answer: str,
        source_doc_id: UUID | None = None, source_chunk_idx: int | None = None,
        category: str = "manual", context_history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any]:
        sql = f"""
            INSERT INTO rag_eval_cases (question, expected_keyword, expected_answer, source_doc_id, source_chunk_idx, category, context_history)
            VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
            RETURNING {_EVAL_COLS};
        """
        hist_json = json.dumps(context_history or [], ensure_ascii=False)
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (question, expected_keyword, expected_answer, source_doc_id, source_chunk_idx, category, hist_json))
            row = await cur.fetchone()
            assert row is not None
            return dict(row)

    async def update_case(
        self, case_id: UUID, question: str, expected_keyword: str, expected_answer: str,
        category: str, context_history: list[dict[str, str]] | None = None,
    ) -> dict[str, Any] | None:
        sql = f"""
            UPDATE rag_eval_cases
            SET question = %s, expected_keyword = %s, expected_answer = %s, category = %s,
                context_history = %s::jsonb, updated_at = NOW()
            WHERE id = %s
            RETURNING {_EVAL_COLS};
        """
        hist_json = json.dumps(context_history or [], ensure_ascii=False)
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (question, expected_keyword, expected_answer, category, hist_json, case_id))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def update_eval_result(
        self, case_id: UUID, hit: bool, rank: int | None, score: float | None,
        faithful: bool | None = None, faithfulness_detail: dict[str, Any] | None = None,
    ) -> None:
        sql = """
            UPDATE rag_eval_cases
            SET last_hit = %s, last_rank = %s, last_score = %s,
                last_faithful = COALESCE(%s, last_faithful),
                last_faithfulness_detail = COALESCE(%s::jsonb, last_faithfulness_detail),
                updated_at = NOW()
            WHERE id = %s;
        """
        detail_json = json.dumps(faithfulness_detail, ensure_ascii=False) if faithfulness_detail is not None else None
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (hit, rank, score, faithful, detail_json, case_id))

    async def delete_case(self, case_id: UUID) -> bool:
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("DELETE FROM rag_eval_cases WHERE id = %s;", (case_id,))
            return cur.rowcount > 0
