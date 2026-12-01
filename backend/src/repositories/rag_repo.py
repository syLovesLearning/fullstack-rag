"""RAG 文档与切片数据仓库（多路只读检索见 `rag_search_repo.RagSearchMixin`）。

001A 重构：4 路检索方法已拆至 RagSearchMixin，本类仅保留文档/切片 CRUD；
`RagRepo` 继承 Mixin，对外公开方法名、参数签名、返回结构 100% 不变。
"""

import json
from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from src.infra.tokenizer import encode_bm25_tokens
from src.repositories.rag_search_repo import RagSearchMixin, _vec_literal

_DOC_COLS = (
    "id, file_name, file_size, status, total_chunks, processed_chunks, error_msg, "
    "claims, outcomes, favor_party, favor_reason, case_detail, created_at"
)


class RagRepo(RagSearchMixin):
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def get_document(self, doc_id: UUID) -> dict[str, Any] | None:
        sql = f"SELECT {_DOC_COLS} FROM rag_documents WHERE id = %s;"
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (doc_id,))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def get_by_hash(self, file_hash: str) -> dict[str, Any] | None:
        sql = f"SELECT {_DOC_COLS} FROM rag_documents WHERE file_hash = %s;"
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (file_hash,))
            row = await cur.fetchone()
            return dict(row) if row else None

    async def create_document(
        self, file_name: str, file_hash: str, file_size: int, owner_id: UUID | None
    ) -> dict[str, Any]:
        sql = f"""
            INSERT INTO rag_documents (file_name, file_hash, file_size, status, owner_id)
            VALUES (%s, %s, %s, 'PENDING', %s)
            RETURNING {_DOC_COLS};
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (file_name, file_hash, file_size, owner_id))
            row = await cur.fetchone()
            assert row is not None
            return dict(row)

    async def update_case_extract(
        self, doc_id: UUID, claims: list[str], outcomes: list[str],
        favor_party: str, favor_reason: str, case_detail: dict[str, Any] | None = None,
    ) -> None:
        party = favor_party if favor_party in ("employee", "employer", "partial", "unknown") else "unknown"
        sql = """
            UPDATE rag_documents
            SET claims = %s::jsonb, outcomes = %s::jsonb, favor_party = %s,
                favor_reason = %s, case_detail = %s::jsonb, updated_at = NOW()
            WHERE id = %s;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(
                sql,
                (json.dumps(claims, ensure_ascii=False), json.dumps(outcomes, ensure_ascii=False),
                 party, favor_reason[:300], json.dumps(case_detail or {}, ensure_ascii=False), doc_id),
            )

    async def list_documents(self) -> list[dict[str, Any]]:
        sql = f"SELECT {_DOC_COLS} FROM rag_documents ORDER BY created_at DESC;"
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql)
            return [dict(r) for r in await cur.fetchall()]

    async def list_chunks(self, doc_id: UUID, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        sql = """
            SELECT id, doc_id, chunk_index, LENGTH(content) AS char_count, content
            FROM rag_chunks WHERE doc_id = %s ORDER BY chunk_index ASC LIMIT %s OFFSET %s;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (doc_id, limit, offset))
            return [dict(r) for r in await cur.fetchall()]

    async def sample_chunks(self, doc_id: UUID | None, limit: int) -> list[dict[str, Any]]:
        where = "WHERE d.status = 'READY'"
        params: list[Any] = []
        if doc_id:
            where += " AND c.doc_id = %s"
            params.append(doc_id)
        params.append(limit)
        sql = f"""
            SELECT c.id, c.doc_id, d.file_name, c.chunk_index, c.content
            FROM rag_chunks c JOIN rag_documents d ON d.id = c.doc_id
            {where} ORDER BY RANDOM() LIMIT %s;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, params)
            return [dict(r) for r in await cur.fetchall()]

    async def update_status(
        self, doc_id: UUID, status: str, total_chunks: int | None = None,
        processed_chunks: int | None = None, error_msg: str = "",
    ) -> None:
        sql = """
            UPDATE rag_documents
            SET status = %s, total_chunks = COALESCE(%s, total_chunks),
                processed_chunks = COALESCE(%s, processed_chunks), error_msg = %s, updated_at = NOW()
            WHERE id = %s;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, (status, total_chunks, processed_chunks, error_msg, doc_id))

    async def clear_chunks(self, doc_id: UUID) -> None:
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("DELETE FROM rag_chunks WHERE doc_id = %s;", (doc_id,))

    async def insert_chunks_batch(self, doc_id: UUID, rows: list[tuple[int, str, list[float]]]) -> None:
        sql = """
            INSERT INTO rag_chunks (doc_id, chunk_index, content, tsv, embedding)
            VALUES (%s, %s, %s, to_tsvector('simple', %s), %s::vector);
        """
        params = [(doc_id, idx, content, encode_bm25_tokens(content), _vec_literal(vec)) for idx, content, vec in rows]
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.executemany(sql, params)

    async def delete_document(self, doc_id: UUID) -> bool:
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("DELETE FROM rag_documents WHERE id = %s;", (doc_id,))
            return cur.rowcount > 0
