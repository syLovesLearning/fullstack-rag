"""014a 库表分组字段与 Repo 可见性过滤 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。

- TC-01 分组文档隔离列表：["public"] 仅见 public，["hr","public"] 见两篇，None 全量兼容
- TC-02 向量与 BM25 分组过滤：user_groups=["public"] 绝不召回 ["hr"] 文档切片
- TC-03 行数红线：rag_repo.py 与 rag_search_repo.py 均 <= 200 行
"""

from pathlib import Path

import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.infra.tokenizer import tokenize_for_bm25
from src.repositories.rag_repo import RagRepo

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
CHUNK_TEXT = "经济补偿 第四十七条 每满一年支付一个月工资"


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


def _vec(one_idx: int = 0) -> list[float]:
    v = [0.0] * 1024
    v[one_idx] = 1.0
    return v


async def _ready_doc(repo: RagRepo, file_name: str, file_hash: str, groups: list[str]):
    doc = await repo.create_document(file_name, file_hash, 10, None, visibility_groups=groups)
    await repo.update_status(doc["id"], "READY")
    return doc


# ------------------------------ TC-01 ------------------------------

@pytest.mark.asyncio
async def test_tc01_group_isolated_list_documents(test_pg_dsn):
    pool = await _pool(test_pg_dsn)
    try:
        await _clean(pool)
        repo = RagRepo(pool)
        hr_doc = await _ready_doc(repo, "(2024)hr秘案.md", "014a-hash-hr", ["hr"])
        pub_doc = await _ready_doc(repo, "L014a_public.md", "014a-hash-public", ["public"])

        pub_only = await repo.list_documents(user_groups=["public"])
        pub_ids = {d["id"] for d in pub_only}
        assert pub_ids == {pub_doc["id"]}, "TC-01 ['public'] 必须仅返回 public 文档，hr 文档不可见"

        both = await repo.list_documents(user_groups=["hr", "public"])
        assert {d["id"] for d in both} == {hr_doc["id"], pub_doc["id"]}, "TC-01 ['hr','public'] 必须返回两篇"

        all_docs = await repo.list_documents()
        assert {d["id"] for d in all_docs} == {hr_doc["id"], pub_doc["id"]}, "TC-01 None（旧调用）必须向后兼容全量返回"

        assert await repo.list_documents(user_groups=[]) == [], "TC-01 空分组列表必须无匹配返回空"

        paged_pub, total_pub = await repo.list_documents_paged(user_groups=["public"])
        assert total_pub == 1 and {d["id"] for d in paged_pub} == {pub_doc["id"]}, "TC-01 分页接口同样必须按分组过滤"
        paged_all, total_all = await repo.list_documents_paged(user_groups=["hr", "public"])
        assert total_all == 2 and len(paged_all) == 2, "TC-01 分页接口多分组应返回两篇"
        paged_empty, total_empty = await repo.list_documents_paged(user_groups=[])
        assert paged_empty == [] and total_empty == 0, "TC-01 分页接口空分组必须返回 ([], 0)"
    finally:
        await _clean(pool)
        await pool.close()


# ------------------------------ TC-02 ------------------------------

@pytest.mark.asyncio
async def test_tc02_vector_and_bm25_group_filter(test_pg_dsn):
    pool = await _pool(test_pg_dsn)
    try:
        await _clean(pool)
        repo = RagRepo(pool)
        hr_doc = await _ready_doc(repo, "(2024)hr秘案.md", "014a-hash-hr", ["hr"])
        pub_doc = await _ready_doc(repo, "L014a_public.md", "014a-hash-public", ["public"])
        for doc in (hr_doc, pub_doc):
            await repo.insert_chunks_batch(doc["id"], [(0, CHUNK_TEXT, _vec())])

        vhits = await repo.search_vector(_vec(), 10, user_groups=["public"])
        assert vhits, "TC-02 public 向量召回不应为空"
        assert all(h["doc_id"] != hr_doc["id"] for h in vhits), "TC-02 向量检索必须过滤 hr 文档切片"
        assert any(h["doc_id"] == pub_doc["id"] for h in vhits), "TC-02 向量检索应召回 public 文档切片"

        tokens = " | ".join(dict.fromkeys(tokenize_for_bm25("经济补偿").split()))
        bhits = await repo.search_bm25(tokens, 10, user_groups=["public"])
        assert bhits, "TC-02 public BM25 召回不应为空"
        assert all(h["doc_id"] != hr_doc["id"] for h in bhits), "TC-02 BM25 检索必须过滤 hr 文档切片"
        assert any(h["doc_id"] == pub_doc["id"] for h in bhits), "TC-02 BM25 检索应召回 public 文档切片"

        unfiltered = await repo.search_vector(_vec(), 10)
        assert {h["doc_id"] for h in unfiltered} == {hr_doc["id"], pub_doc["id"]}, "TC-02 None（旧调用）必须保持全量兼容"
    finally:
        await _clean(pool)
        await pool.close()


# ------------------------------ TC-03 ------------------------------

def test_tc03_line_guards():
    for rel in ("src/repositories/rag_repo.py", "src/repositories/rag_search_repo.py"):
        lines = len((BACKEND / rel).read_text(encoding="utf-8").splitlines())
        assert lines <= 200, f"TC-03 {rel} 超出 200 行红线: {lines} > 200"
