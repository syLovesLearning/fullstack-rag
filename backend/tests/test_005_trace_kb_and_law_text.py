"""005 全链路 Trace、知识库分页与图谱完整法条正文 — 不可篡改考卷（TC-01 ~ TC-06）。"""

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx
import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.api.deps import create_access_token, get_rag_repo
from src.config import settings
from src.main import app
from src.repositories.rag_repo import RagRepo
from src.schemas.auth import AuthContext
from src.schemas.rag import AskRequest
from src.services.law_graph_service import LawGraphService
from src.services.rag_service import RagService

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
ADMIN_DSN = "postgresql://postgres:postgres@localhost:5432/postgres"
TEST_DSN = "postgresql://postgres:postgres@localhost:5432/rag_db_test"


class _FakeGraphRepo:
    def __init__(self, docs: list[dict], law_hit: dict | None = None) -> None:
        self._docs = docs
        self._law_hit = law_hit

    async def list_documents(self) -> list[dict]:
        return self._docs

    async def list_documents_paged(self, page: int = 1, page_size: int = 20, keyword: str = "", doc_type: str = "all"):
        rows = self._docs
        if keyword:
            rows = [r for r in rows if keyword in r["file_name"]]
        if doc_type == "law":
            rows = [r for r in rows if r["file_name"].startswith("L")]
        start = (page - 1) * page_size
        return rows[start:start + page_size], len(rows)

    async def find_law_full_text(self, law_name: str, cn_article: str, num_article: str):
        return self._law_hit


# ------------------------------ TC-01 & TC-02 ------------------------------

@pytest.mark.asyncio
async def test_tc01_law_graph_populates_full_law_text() -> None:
    doc = {
        "id": uuid4(), "file_name": "案例一_经济补偿金.md", "status": "READY",
        "favor_party": "employee", "favor_reason": "支持补偿", "claims": ["经济补偿"], "outcomes": ["支持"],
        "case_detail": {"claim_items": [{"claim": "经济补偿", "citation": "《劳动合同法》第47条"}]},
    }
    hit = {
        "doc_id": uuid4(), "file_name": "L01_劳动合同法.md", "chunk_index": 12,
        "content": "第四十七条 经济补偿按劳动者在本单位工作的年限，每满一年支付一个月工资的标准向劳动者支付。",
    }
    res = await LawGraphService(_FakeGraphRepo([doc], law_hit=hit)).build_graph()
    assert len(res.laws) == 1
    assert "第四十七条" in res.laws[0].full_text
    assert res.laws[0].source_file == "L01_劳动合同法.md"
    assert res.laws[0].source_chunk_index == 12


def test_tc02_missing_law_full_text_degrades_safely() -> None:
    doc = {
        "id": uuid4(), "file_name": "案例二_未入库法规.md", "status": "READY",
        "favor_party": "employer", "favor_reason": "合法解除", "claims": ["赔偿金"], "outcomes": ["驳回"],
        "case_detail": {"claim_items": [{"claim": "赔偿金", "citation": "《劳动合同法》第39条"}]},
    }
    app.dependency_overrides[get_rag_repo] = lambda: _FakeGraphRepo([doc], law_hit=None)
    token = create_access_token(AuthContext(user_id=uuid4(), username="tester", role="user", groups=["public"]))
    try:
        with TestClient(app) as client:
            resp = client.get("/api/v1/rag/law-graph", headers={"Authorization": f"Bearer {token}"})
            assert resp.status_code == 200
            law = resp.json()["laws"][0]
            assert law["full_text"] == "" and law["source_file"] == "" and law["source_chunk_index"] is None
    finally:
        app.dependency_overrides.clear()


# ------------------------------ TC-03 ------------------------------

def test_tc03_documents_paging_and_backward_compat() -> None:
    docs = [
        {"id": uuid4(), "file_name": f"L0{i}_劳动合同法.md", "file_size": 100, "status": "READY"}
        for i in range(1, 4)
    ] + [{"id": uuid4(), "file_name": "(2025)浙01民终1号.md", "file_size": 200, "status": "READY"}]
    app.dependency_overrides[get_rag_repo] = lambda: _FakeGraphRepo(docs)
    token = create_access_token(AuthContext(user_id=uuid4(), username="tester", role="user", groups=["public"]))
    headers = {"Authorization": f"Bearer {token}"}
    try:
        with TestClient(app) as client:
            r_all = client.get("/api/v1/rag/documents", headers=headers)
            assert r_all.status_code == 200 and isinstance(r_all.json(), list) and len(r_all.json()) == 4
            r_paged = client.get("/api/v1/rag/documents?page=1&page_size=2&doc_type=law", headers=headers)
            assert r_paged.status_code == 200
            body = r_paged.json()
            assert body["total"] == 3 and body["page"] == 1 and body["page_size"] == 2 and len(body["items"]) == 2
    finally:
        app.dependency_overrides.clear()


# ------------------------------ TC-04（真实 PG，不可用则 skip） ------------------------------

@pytest.fixture(scope="module")
def test_dsn_005():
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
        pytest.skip(f"PostgreSQL 不可用，跳过 TC-04：{exc}")
    return TEST_DSN


@pytest.mark.asyncio
async def test_tc04_pg_find_law_full_text_and_paged_docs(test_dsn_005) -> None:
    pool = AsyncConnectionPool(conninfo=test_dsn_005, min_size=1, max_size=5, open=False, kwargs={"row_factory": dict_row})
    await pool.open()
    repo = RagRepo(pool)
    vec = [1.0] + [0.0] * 1023
    try:
        law_doc = await repo.create_document("L01_劳动合同法.md", "hash-005-law", 100, None)
        case_doc = await repo.create_document("(2025)案例_引用47条.md", "hash-005-case", 100, None)
        await repo.insert_chunks_batch(law_doc["id"], [(0, "第四十七条 经济补偿按劳动者在本单位工作的年限计算。", vec)])
        await repo.insert_chunks_batch(case_doc["id"], [(0, "[案例:测试] 本案适用劳动合同法第四十七条。", vec)])
        await repo.update_status(law_doc["id"], "READY")
        await repo.update_status(case_doc["id"], "READY")

        hit = await repo.find_law_full_text("劳动合同法", "第四十七条", "第47条")
        assert hit is not None and hit["file_name"] == "L01_劳动合同法.md"
        assert "经济补偿" in hit["content"]

        law_rows, law_total = await repo.list_documents_paged(page=1, page_size=10, doc_type="law")
        assert law_total == 1 and law_rows[0]["file_name"] == "L01_劳动合同法.md"
    finally:
        async with pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("TRUNCATE rag_eval_cases, rag_chunks, rag_documents, users CASCADE;")
        await pool.close()


# ------------------------------ TC-05 ------------------------------

class _MiniEmbed:
    async def aget_query_embedding(self, q: str) -> list[float]:
        return [1.0] + [0.0] * 1023


class _MiniRepo:
    async def search_vector(self, vec, limit, doc_ids=None):
        return [{"chunk_id": uuid4(), "doc_id": uuid4(), "file_name": "L01_劳动合同法.md", "chunk_index": 0, "score": 0.9, "content": "第四十七条 经济补偿标准"}]

    async def search_bm25(self, q, limit, doc_ids=None):
        return []

    async def search_law_chunks(self, vec, q, limit=3, doc_ids=None):
        return []

    async def search_cases_by_articles(self, patterns, limit, doc_ids=None):
        return []


class _FakeLlmHttp:
    async def post(self, url, **kwargs):
        req = httpx.Request("POST", url)
        return httpx.Response(200, request=req, json={"choices": [{"message": {"content": "1. 结论：每满一年支付一个月工资 [1]。"}}]})


@pytest.mark.asyncio
async def test_tc05_llm_generate_trace_contains_context_and_chars(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_mode", "llm")
    monkeypatch.setattr(settings, "llm_api_key", "test-valid-key")
    svc = RagService(_MiniRepo(), _MiniEmbed(), _FakeLlmHttp())
    res = await svc.ask(AskRequest(question="经济补偿怎么算", search_mode="vector", top_k=3))
    gen_step = next((t for t in res.traces if t.step == "6_llm_generate"), None)
    assert gen_step is not None
    assert gen_step.detail["context_chunks"] >= 1
    assert gen_step.detail["answer_chars"] > 0


# ------------------------------ TC-06 ------------------------------

def test_tc06_line_guard_all_files() -> None:
    py_offenders = [
        f"{p.relative_to(BACKEND)}={len(p.read_text(encoding='utf-8').splitlines())}"
        for p in (BACKEND / "src").rglob("*.py")
        if len(p.read_text(encoding="utf-8").splitlines()) > 200
    ]
    assert not py_offenders, f"后端超 200 行红线: {py_offenders}"
    assert len((BACKEND / "src" / "services" / "rag_service.py").read_text(encoding="utf-8").splitlines()) <= 185

    fe_files = [
        FRONTEND / "src" / "api" / "ragClient.ts",
        FRONTEND / "src" / "api" / "lawGraphClient.ts",
        FRONTEND / "src" / "composables" / "useChatHistory.ts",
        FRONTEND / "src" / "components" / "KnowledgeBaseView.vue",
        FRONTEND / "src" / "components" / "CaseTableView.vue",
        FRONTEND / "src" / "components" / "TracePanel.vue",
        FRONTEND / "src" / "components" / "LawCaseGraphView.vue",
        FRONTEND / "src" / "views" / "RagWorkspaceView.vue",
    ]
    fe_offenders = [
        f"{p.relative_to(FRONTEND)}={len(p.read_text(encoding='utf-8').splitlines())}"
        for p in fe_files
        if len(p.read_text(encoding="utf-8").splitlines()) > 200
    ]
    assert not fe_offenders, f"前端超 200 行红线: {fe_offenders}"
