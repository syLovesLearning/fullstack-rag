"""RAG 多路检索查询 Mixin：pgvector 向量 / tsvector BM25 / 独立法条通道 / 法条→案例关联。

仅承载只读检索 SQL，宿主类（RagRepo）须提供 `self._pool`（AsyncConnectionPool）。
001A 重构：本文件内容逐字搬迁自原 rag_repo.py，SQL 与打分逻辑零变更。
"""

from typing import Any
from uuid import UUID

from psycopg_pool import AsyncConnectionPool

from src.infra.tokenizer import encode_bm25_tokens

_LAW_FILTER = (
    "NOT (d.file_name LIKE '(%%' OR d.file_name LIKE '（%%' OR c.content LIKE '[案例:%%') "
    "AND (d.file_name LIKE 'L%%' OR c.content LIKE '[法条:%%' OR d.file_name LIKE '%%法%%' "
    "OR d.file_name LIKE '%%条例%%' OR d.file_name LIKE '%%解释%%' OR d.file_name LIKE '%%办法%%' "
    "OR d.file_name LIKE '%%规定%%' OR d.file_name LIKE '%%规则%%' OR d.file_name LIKE '%%意见%%' OR d.file_name LIKE '%%通知%%')"
)


def _vec_literal(vec: list[float]) -> str:
    """将浮点向量格式化为 pgvector 字面量 '[1.000000,2.000000]'。"""
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


def _bm25_tsquery(raw: str) -> str:
    """003：查询侧与入库 tsv 同源走 encode_bm25_tokens，输出纯 ASCII 的 OR tsquery；无词元返回空串。"""
    terms = list(dict.fromkeys(encode_bm25_tokens(raw).split()))
    return " | ".join(terms)


def _apply_groups(where: str, params: list[Any], user_groups: list[str] | None) -> str:
    if user_groups is not None:
        params.append(list(user_groups))
        return where + " AND d.visibility_groups && %s::text[]"
    return where


class RagSearchMixin:
    """四路只读检索方法集合，依赖宿主类注入的 `self._pool`。"""

    _pool: AsyncConnectionPool

    async def search_vector(
        self, query_vec: list[float], limit: int, doc_ids: list[UUID] | None = None,
        user_groups: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        vec_str = _vec_literal(query_vec)
        where = "WHERE d.status = 'READY'"
        params: list[Any] = [vec_str]
        if doc_ids:
            where += " AND c.doc_id = ANY(%s)"
            params.append(doc_ids)
        where = _apply_groups(where, params, user_groups)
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
        self, bm25_tokens: str, limit: int, doc_ids: list[UUID] | None = None,
        user_groups: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        tsquery = _bm25_tsquery(bm25_tokens)
        if not tsquery:
            return []
        where = "WHERE d.status = 'READY' AND c.tsv @@ query"
        params: list[Any] = [tsquery]
        if doc_ids:
            where += " AND c.doc_id = ANY(%s)"
            params.append(doc_ids)
        where = _apply_groups(where, params, user_groups)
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
        self, query_vec: list[float] | None, bm25_tokens: str, limit: int = 3,
        doc_ids: list[UUID] | None = None, user_groups: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """独立法条召回通道：只在法条/司法解释文档中检索，避免被海量案例挤出 Top-K。"""
        where = f"WHERE d.status = 'READY' AND {_LAW_FILTER}"
        params: list[Any] = []
        if doc_ids:
            where += " AND c.doc_id = ANY(%s)"
            params.append(doc_ids)
        where = _apply_groups(where, params, user_groups)
        if query_vec is not None:
            vec_str = _vec_literal(query_vec)
            sql = f"""
                SELECT c.id AS chunk_id, c.doc_id, d.file_name, c.chunk_index, c.content,
                       ROUND((1 - (c.embedding <=> %s::vector))::numeric, 4)::float AS score
                FROM rag_chunks c JOIN rag_documents d ON d.id = c.doc_id
                {where} ORDER BY c.embedding <=> %s::vector LIMIT %s;
            """
            exec_params = [vec_str, *params, vec_str, limit]
        elif tsq := _bm25_tsquery(bm25_tokens):
            sql = f"""
                WITH q AS (SELECT to_tsquery('simple', %s) AS query)
                SELECT c.id AS chunk_id, c.doc_id, d.file_name, c.chunk_index, c.content,
                       ROUND(ts_rank_cd(c.tsv, query)::numeric, 4)::float AS score
                FROM rag_chunks c JOIN rag_documents d ON d.id = c.doc_id CROSS JOIN q
                {where} AND c.tsv @@ query ORDER BY score DESC LIMIT %s;
            """
            exec_params = [tsq, *params, limit]
        else:
            return []
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, exec_params)
            return [dict(r) for r in await cur.fetchall()]

    async def search_cases_by_articles(
        self, patterns: list[str], limit: int, doc_ids: list[UUID] | None = None,
        user_groups: list[str] | None = None,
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
        where = _apply_groups(where, params, user_groups)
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

    async def find_law_full_text(
        self, law_name: str, cn_article: str, num_article: str
    ) -> dict[str, Any] | None:
        """005/fix-003：按法名与条号反查完整法条切片；条号边界优先，隔离《…实施条例》。"""
        exclude = ""
        if "劳动合同法" in law_name and "实施条例" not in law_name:
            exclude = "AND d.file_name NOT ILIKE '%%实施条例%%'"
        sql = f"""
            SELECT c.doc_id, d.file_name, c.chunk_index, c.content
            FROM rag_chunks c JOIN rag_documents d ON d.id = c.doc_id
            WHERE d.status = 'READY' AND {_LAW_FILTER}
              AND d.file_name ILIKE %s
              AND (c.content ILIKE %s OR c.content ILIKE %s)
              {exclude}
            ORDER BY
              CASE WHEN c.content ~ ('(^|\\n|\\s)' || '(' || %s || ')' || '(\\s|$|　)') THEN 0 ELSE 1 END,
              c.chunk_index ASC LIMIT 1;
        """
        params = (f"%{law_name}%", f"%{cn_article}%", f"%{num_article}%", f"{cn_article}|{num_article}")
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, params)
            row = await cur.fetchone()
            return dict(row) if row else None

    async def fetch_adjacent_chunks(
        self, pairs: list[tuple[UUID, int]]
    ) -> dict[tuple[UUID, int], str]:
        """007：单条 SQL 批量查询相邻切片文本，自动忽略负索引。"""
        valid = [(d, i) for d, i in dict.fromkeys(pairs) if i >= 0]
        if not valid:
            return {}
        sql = """
            SELECT c.doc_id, c.chunk_index, c.content
            FROM rag_chunks c
            JOIN (
                SELECT unnest(%s::uuid[]) AS doc_id, unnest(%s::int[]) AS chunk_index
            ) p ON c.doc_id = p.doc_id AND c.chunk_index = p.chunk_index;
        """
        async with self._pool.connection() as conn, conn.cursor() as cur:
            await cur.execute(sql, ([d for d, _ in valid], [i for _, i in valid]))
            return {(r["doc_id"], int(r["chunk_index"])): str(r["content"]) for r in await cur.fetchall()}
