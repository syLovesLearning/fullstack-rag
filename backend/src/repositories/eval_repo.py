"""RAG 测试集与评测结果数据仓库。"""

from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool


class EvalRepo:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def list_cases(self) -> list[dict[str, Any]]:
        sql = """
            SELECT id, question, expected_keyword, expected_answer, source_doc_id,
                   source_chunk_idx, category, last_hit, last_rank, last_score, created_at
            FROM rag_eval_cases ORDER BY created_at DESC;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql)
            return [dict(r) for r in await cur.fetchall()]

    async def create_case(
        self, question: str, expected_keyword: str, expected_answer: str,
        source_doc_id: UUID | None = None, source_chunk_idx: int | None = None, category: str = "manual",
    ) -> dict[str, Any]:
        sql = """
            INSERT INTO rag_eval_cases (question, expected_keyword, expected_answer, source_doc_id, source_chunk_idx, category)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id, question, expected_keyword, expected_answer, source_doc_id,
                      source_chunk_idx, category, last_hit, last_rank, last_score, created_at;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (question, expected_keyword, expected_answer, source_doc_id, source_chunk_idx, category))
            row = await cur.fetchone()
            assert row is not None
            return dict(row)

    async def update_case(
        self, case_id: UUID, question: str, expected_keyword: str, expected_answer: str, category: str
    ) -> dict[str, Any] | None:
        sql = """
            UPDATE rag_eval_cases
            SET question = %s, expected_keyword = %s, expected_answer = %s, category = %s, updated_at = NOW()
            WHERE id = %s
            RETURNING id, question, expected_keyword, expected_answer, source_doc_id,
                      source_chunk_idx, category, last_hit, last_rank, last_score, created_at;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (question, expected_keyword, expected_answer, category, case_id))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def update_eval_result(
        self, case_id: UUID, hit: bool, rank: int | None, score: float | None
    ) -> None:
        sql = """
            UPDATE rag_eval_cases
            SET last_hit = %s, last_rank = %s, last_score = %s, updated_at = NOW()
            WHERE id = %s;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (hit, rank, score, case_id))

    async def delete_case(self, case_id: UUID) -> bool:
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("DELETE FROM rag_eval_cases WHERE id = %s;", (case_id,))
            return cur.rowcount > 0
