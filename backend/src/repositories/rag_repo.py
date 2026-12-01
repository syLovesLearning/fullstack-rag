"""RAG 文档与多路索引（pgvector + tsvector BM25 + 独立法条通道 + 法条→案例关联）数据仓库。"""

import json
from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from src.infra.tokenizer import tokenize_for_bm25

_DOC_COLS = (
    "id, file_name, file_size, status, total_chunks, processed_chunks, error_msg, "
    "claims, outcomes, favor_party, favor_reason, case_detail, created_at"
)
_LAW_FILTER = (
    "NOT (d.file_name LIKE '(%%' OR d.file_name LIKE '（%%' OR c.content LIKE '[案例:%%') "
    "AND (d.file_name LIKE 'L%%' OR c.content LIKE '[法条:%%' OR d.file_name LIKE '%%法%%' "
    "OR d.file_name LIKE '%%条例%%' OR d.file_name LIKE '%%解释%%' OR d.file_name LIKE '%%办法%%' "
    "OR d.file_name LIKE '%%规定%%' OR d.file_name LIKE '%%规则%%' OR d.file_name LIKE '%%意见%%' OR d.file_name LIKE '%%通知%%')"
)


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


class RagRepo:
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
        params = [(doc_id, idx, content, tokenize_for_bm25(content), _vec_literal(vec)) for idx, content, vec in rows]
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.executemany(sql, params)

    async def delete_document(self, doc_id: UUID) -> bool:
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("DELETE FROM rag_documents WHERE id = %s;", (doc_id,))
            return cur.rowcount > 0

    async def search_vector(
        self, query_vec: list[float], limit: int, doc_ids: list[UUID] | None = None
    ) -> list[dict[str, Any]]:
        vec_str = _vec_literal(query_vec)
        where = "WHERE d.status = 'READY'"
        params: list[Any] = [vec_str]
        if doc_ids:
            where += " AND c.doc_id = ANY(%s)"
            params.append(doc_ids)
        params.extend([vec_str, limit])
        sql = f"""
            SELECT c.id AS chunk_id, c.doc_id, d.file_name, c.chunk_index, c.content,
                   ROUND((1 - (c.embedding <=> %s::vector))::numeric, 4)::float AS score
            FROM rag_chunks c JOIN rag_documents d ON d.id = c.doc_id
            {where} ORDER BY c.embedding <=> %s::vector LIMIT %s;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, params)
            return [dict(r) for r in await cur.fetchall()]

    async def search_bm25(
        self, bm25_tokens: str, limit: int, doc_ids: list[UUID] | None = None
    ) -> list[dict[str, Any]]:
        if not bm25_tokens.strip():
            return []
        where = "WHERE d.status = 'READY' AND c.tsv @@ query"
        params: list[Any] = [bm25_tokens]
        if doc_ids:
            where += " AND c.doc_id = ANY(%s)"
            params.append(doc_ids)
        params.append(limit)
        sql = f"""
            WITH q AS (SELECT to_tsquery('simple', %s) AS query)
            SELECT c.id AS chunk_id, c.doc_id, d.file_name, c.chunk_index, c.content,
                   ROUND(ts_rank_cd(c.tsv, query)::numeric, 4)::float AS score
            FROM rag_chunks c JOIN rag_documents d ON d.id = c.doc_id CROSS JOIN q
            {where} ORDER BY score DESC LIMIT %s;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, params)
            return [dict(r) for r in await cur.fetchall()]

    async def search_law_chunks(
        self, query_vec: list[float] | None, bm25_tokens: str, limit: int = 3, doc_ids: list[UUID] | None = None
    ) -> list[dict[str, Any]]:
        """独立法条召回通道：只在法条/司法解释文档中检索，避免被海量案例挤出 Top-K。"""
        where = f"WHERE d.status = 'READY' AND {_LAW_FILTER}"
        params: list[Any] = []
        if doc_ids:
            where += " AND c.doc_id = ANY(%s)"
            params.append(doc_ids)
        if query_vec is not None:
            vec_str = _vec_literal(query_vec)
            sql = f"""
                SELECT c.id AS chunk_id, c.doc_id, d.file_name, c.chunk_index, c.content,
                       ROUND((1 - (c.embedding <=> %s::vector))::numeric, 4)::float AS score
                FROM rag_chunks c JOIN rag_documents d ON d.id = c.doc_id
                {where} ORDER BY c.embedding <=> %s::vector LIMIT %s;
            """
            exec_params = [vec_str, *params, vec_str, limit]
        elif bm25_tokens.strip():
            sql = f"""
                WITH q AS (SELECT to_tsquery('simple', %s) AS query)
                SELECT c.id AS chunk_id, c.doc_id, d.file_name, c.chunk_index, c.content,
                       ROUND(ts_rank_cd(c.tsv, query)::numeric, 4)::float AS score
                FROM rag_chunks c JOIN rag_documents d ON d.id = c.doc_id CROSS JOIN q
                {where} AND c.tsv @@ query ORDER BY score DESC LIMIT %s;
            """
            exec_params = [bm25_tokens, *params, limit]
        else:
            return []
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, exec_params)
            return [dict(r) for r in await cur.fetchall()]

    async def search_cases_by_articles(
        self, patterns: list[str], limit: int, doc_ids: list[UUID] | None = None
    ) -> list[dict[str, Any]]:
        if not patterns:
            return []
        where = (
            "WHERE d.status = 'READY' AND (d.file_name LIKE '(%%' OR d.file_name LIKE '（%%' OR c.content LIKE '[案例:%%') "
            "AND (d.case_detail::text ILIKE ANY(%s) OR c.content ILIKE ANY(%s))"
        )
        params: list[Any] = [patterns, patterns]
        if doc_ids:
            where += " AND c.doc_id = ANY(%s)"
            params.append(doc_ids)
        params.append(limit)
        sql = f"""
            SELECT DISTINCT ON (c.doc_id)
                   c.id AS chunk_id, c.doc_id, d.file_name, c.chunk_index, c.content,
                   CASE
                     WHEN c.content LIKE '%%本院认为%%' THEN 1.0
                     WHEN c.content LIKE '%%裁判结果%%' THEN 0.9
                     ELSE 0.75
                   END::float AS score
            FROM rag_chunks c JOIN rag_documents d ON d.id = c.doc_id
            {where} ORDER BY c.doc_id, score DESC, c.chunk_index ASC LIMIT %s;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, params)
            return [dict(r) for r in await cur.fetchall()]
