"""003 跨平台中文 BM25 加固 + 可选 Rerank 精排 — 不可篡改考卷（TC-01 ~ TC-05）。

契约来源：docs/backlog/003_bm25_cross_platform_and_rerank.md 第 4 节。
- TC-01 encode_bm25_tokens 纯 ASCII、中英关键词确定性往返
- TC-02 真实 PostgreSQL 中文 BM25 稳定命中且 score>0（不依赖 OS locale）
- TC-03 Rerank 精排生效（本地降级）并写入 4.5_rerank Trace
- TC-04 /rerank 返回 500/超时时不抛错、安全降级并记录告警
- TC-05 200 行红线（rag_service ≤185）& 旧测试零删改
"""

import ast
import re
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.config import settings
from src.infra.tokenizer import encode_bm25_tokens, tokenize_for_bm25
from src.repositories.rag_repo import RagRepo
from src.schemas.rag import AskRequest, SourceChunk
from src.services.rerank_service import RerankService
from src.services.rag_service import RagService

BACKEND = Path(__file__).resolve().parents[1]
SRC_DIR = BACKEND / "src"
TEST_DIR = BACKEND / "tests"
ADMIN_DSN = "postgresql://postgres:postgres@localhost:5432/postgres"
TEST_DSN = "postgresql://postgres:postgres@localhost:5432/rag_db_test"
CJK_RE = re.compile(r"[一-鿿]")


# ------------------------------ TC-01 ------------------------------

def test_tc01_encode_bm25_ascii_and_deterministic_roundtrip() -> None:
    enc = encode_bm25_tokens("第47条 经济补偿 N+1")
    assert enc.isascii()
    assert not CJK_RE.search(enc)  # 中文词元已全部映射为 ASCII
    toks = enc.split()
    assert "47" in toks and "n" in toks and "1" in toks  # 英文/数字原样（英文已 lower）
    assert encode_bm25_tokens("经济补偿") == encode_bm25_tokens("经济补偿")  # 确定性

    # 中英关键词确定性往返：查询词元与文档词元同源编码，可在 tsvector/tsquery 间匹配
    doc_enc = set(encode_bm25_tokens("用人单位违法解除劳动合同的，应当支付经济补偿").split())
    q_enc = set(encode_bm25_tokens("劳动合同 经济补偿").split())
    for kw in ("劳动", "合同", "经济", "补偿"):
        kw_tokens = set(encode_bm25_tokens(kw).split())
        assert kw_tokens & doc_enc and kw_tokens & q_enc
    # 区别于旧函数：旧分词仍含中文，编码函数输出不含中文
    assert CJK_RE.search(tokenize_for_bm25("经济补偿"))


# ------------------------------ TC-02（真实 PG，不可用则 skip） ------------------------------

@pytest.fixture(scope="module")
def test_dsn_003():
    import psycopg

    sql = (BACKEND / "scripts" / "init_db.sql").read_text(encoding="utf-8")
    try:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = 'rag_db_test'")
            if cur.fetchone() is None:
                cur.execute('CREATE DATABASE "rag_db_test"')
        lines = [ln for ln in sql.splitlines() if not ln.lstrip().startswith("--")]
        stmts = [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
        with psycopg.connect(TEST_DSN, autocommit=True) as conn, conn.cursor() as cur:
            for st in stmts:
                cur.execute(st + ";")
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PostgreSQL 不可用，跳过 TC-02：{exc}")
    return TEST_DSN


def _vec(one_idx: int, dim: int = 1024) -> list[float]:
    v = [0.0] * dim
    v[one_idx] = 1.0
    return v


@pytest.mark.asyncio
async def test_tc02_chinese_bm25_hits_regardless_of_locale(test_dsn_003) -> None:
    pool = AsyncConnectionPool(conninfo=test_dsn_003, min_size=1, max_size=5, open=False,
                               kwargs={"row_factory": dict_row})
    await pool.open()
    repo = RagRepo(pool)
    doc_id = None
    try:
        doc = await repo.create_document("bm25_cross_platform_003.md", "hash-bm25-003-unique", 10, None)
        doc_id = doc["id"]
        await repo.insert_chunks_batch(doc_id, [
            (0, "用人单位解除劳动合同，应当依法向劳动者支付经济补偿。", _vec(0)),
            (1, "今天天气晴朗，完全无关的户外活动描述。", _vec(1)),
        ])
        await repo.update_status(doc_id, "READY")

        # 调用方直接给中文原文（不经任何分词），由 repo 边界统一编码，模拟任意 OS locale
        hits = await repo.search_bm25("劳动合同 经济补偿", 10)
        assert hits, "中文 BM25 必须命中"
        assert hits[0]["chunk_index"] == 0  # 强相关法条片段排第一
        assert all(h["score"] and h["score"] > 0 for h in hits)

        async with pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("SELECT tsv::text AS tsv FROM rag_chunks WHERE doc_id = %s;", (doc_id,))
            tsv_rows = [r["tsv"] for r in await cur.fetchall()]
        assert tsv_rows and all(t.isascii() for t in tsv_rows)  # 落库 tsv 纯 ASCII → locale 免疫
    finally:
        async with pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("TRUNCATE rag_eval_cases, rag_chunks, rag_documents, users CASCADE;")
        await pool.close()


# ------------------------------ TC-03 ------------------------------

class _ConstEmbed:
    async def aget_query_embedding(self, query: str) -> list[float]:
        return _vec(0)


class _BoomIfCalledHttp:
    async def post(self, url, **kwargs):  # 本地降级 Rerank / retrieve_only 不应触发任何 HTTP
        raise AssertionError(f"不应发起 HTTP 请求: {url}")


class _MultiVectorRepo:
    """向量通道返回 4 条：前 3 条与问题无关且初始排名靠前，第 4 条强相关但初始排末位。"""

    _CONTENTS = [
        "苹果香蕉与水果市场价格行情波动",
        "今天天气晴朗适合户外登山运动",
        "公司年会团建活动通知与安排",
        "用人单位违法解除劳动合同，劳动者可依法主张经济补偿与赔偿金。",
    ]

    async def search_vector(self, vec, limit, doc_ids=None):
        return [{
            "chunk_id": uuid4(), "doc_id": uuid4(), "file_name": f"doc{i}.md",
            "chunk_index": i, "score": 0.9 - i * 0.01, "content": c,
        } for i, c in enumerate(self._CONTENTS)]

    async def search_bm25(self, query, limit, doc_ids=None):
        return []

    async def search_law_chunks(self, q_vec, bm25_query, limit=3, doc_ids=None):
        return []

    async def search_cases_by_articles(self, patterns, limit, doc_ids=None):
        return []


@pytest.mark.asyncio
async def test_tc03_rerank_reorders_and_traces(monkeypatch) -> None:
    monkeypatch.setattr(settings, "rerank_base_url", "")  # 强制本地降级，确定性可测
    svc = RagService(_MultiVectorRepo(), _ConstEmbed(), _BoomIfCalledHttp())
    res = await svc.retrieve(AskRequest(
        question="解除劳动合同经济补偿", search_mode="vector", top_k=4, enable_rerank=True,
    ))
    step = next((s for s in res.traces if s.step == "4.5_rerank"), None)
    assert step is not None
    assert step.detail["provider"] == "local" and step.detail["degraded"] is False
    assert len(res.sources) == 4
    # 强相关片段（chunk_index=3）经精排后升到第一
    assert res.sources[0].chunk_index == 3


# ------------------------------ TC-04 ------------------------------

class _Http500:
    async def post(self, url, **kwargs):
        req = httpx.Request("POST", url)
        return httpx.Response(500, request=req)  # raise_for_status() 将抛 HTTPStatusError


@pytest.mark.asyncio
async def test_tc04_rerank_http_error_degrades_locally(monkeypatch) -> None:
    monkeypatch.setattr(settings, "rerank_base_url", "http://127.0.0.1:9/rerank")
    cands = [
        SourceChunk(chunk_id=uuid4(), doc_id=uuid4(), file_name=f"c{i}.md", chunk_index=i,
                    score=0.1 * i, content=c)
        for i, c in enumerate([
            "无关的水果行情", "无关的天气情况",
            "劳动合同解除后的经济补偿计算", "用人单位支付赔偿金的法律依据",
        ])
    ]
    selected, detail = await RerankService(_Http500()).rerank("劳动合同经济补偿", cands, 3)
    assert detail["provider"] == "local"
    assert detail["degraded"] is True and detail["error"]  # 记录降级告警
    assert len(selected) == 3  # 不抛 500，正常本地截断


# ------------------------------ TC-05 ------------------------------

def test_tc05_line_guard_and_legacy_tests_intact() -> None:
    offenders = [
        f"{p.relative_to(BACKEND)}={len(p.read_text(encoding='utf-8').splitlines())}"
        for p in SRC_DIR.rglob("*.py")
        if len(p.read_text(encoding="utf-8").splitlines()) > 200
    ]
    assert not offenders, f"超 200 行红线: {offenders}"

    service_lines = len((SRC_DIR / "services" / "rag_service.py").read_text(encoding="utf-8").splitlines())
    assert service_lines <= 185, f"Gemini 额外约束 rag_service ≤185 行，实际 {service_lines}"
    for rel in ("services/rerank_service.py", "infra/tokenizer.py", "repositories/rag_search_repo.py"):
        assert len((SRC_DIR / rel).read_text(encoding="utf-8").splitlines()) <= 200

    expected = {"test_unit_core.py": 18, "test_api_routes.py": 9, "test_repo_db.py": 6, "test_api_smoke.py": 2}
    total = 0
    for fname, count in expected.items():
        tree = ast.parse((TEST_DIR / fname).read_text(encoding="utf-8"))
        n = sum(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
            for node in ast.walk(tree)
        )
        assert n == count, f"{fname} 旧测试数量被改动: {n} != {count}"
        total += n
    assert total == 35
