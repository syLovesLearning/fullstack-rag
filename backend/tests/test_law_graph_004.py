"""004 法条→案例关联图谱与裁判逻辑下钻 — 不可篡改考卷（TC-01 ~ TC-05）。"""

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from src.api.deps import create_access_token, get_rag_repo
from src.main import app
from src.schemas.auth import AuthContext
from src.services.law_graph_service import LawGraphService

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


class _FakeRepo:
    def __init__(self, docs: list[dict]) -> None:
        self._docs = docs

    async def list_documents(self) -> list[dict]:
        return self._docs


# ------------------------------ TC-01 ------------------------------

@pytest.mark.asyncio
async def test_tc01_substantive_article_normalization_and_noise_filter() -> None:
    d1, d2 = uuid4(), uuid4()
    docs = [
        {
            "id": d1,
            "file_name": "案例一_经济补偿金纠纷.md",
            "status": "READY",
            "favor_party": "employee",
            "favor_reason": "违法解除应支付经济补偿",
            "claims": ["支付经济补偿金"],
            "outcomes": ["支持经济补偿"],
            "case_detail": {
                "claim_items": [
                    {"claim": "经济补偿", "citation": "《劳动合同法》第47条、《民事诉讼法》第64条", "verdict": "supported", "outcome": "支持"}
                ]
            },
        },
        {
            "id": d2,
            "file_name": "案例二_解除合同争议.md",
            "status": "READY",
            "favor_party": "employer",
            "favor_reason": "严重违纪合法解除",
            "claims": ["违法解除赔偿金"],
            "outcomes": ["驳回请求"],
            "case_detail": {
                "claim_items": [
                    {"claim": "赔偿金", "citation": "《劳动合同法》第四十七条", "verdict": "rejected", "outcome": "驳回"}
                ]
            },
        },
    ]
    res = await LawGraphService(_FakeRepo(docs)).build_graph()
    assert len(res.laws) == 1
    law = res.laws[0]
    assert law.law_id == "劳动合同法:第四十七条"
    assert law.case_count == 2
    assert all("民事诉讼法" not in node.law_name for node in res.laws)


# ------------------------------ TC-02 ------------------------------

@pytest.mark.asyncio
async def test_tc02_favor_stats_and_edges_alignment() -> None:
    d1, d2 = uuid4(), uuid4()
    docs = [
        {
            "id": d1, "file_name": "A案.md", "status": "READY", "favor_party": "employee",
            "favor_reason": "支持劳动者", "claims": ["双倍工资"], "outcomes": ["支持"],
            "case_detail": {"claim_items": [{"claim": "双倍工资", "citation": "《劳动合同法》第82条"}]},
        },
        {
            "id": d2, "file_name": "B案.md", "status": "READY", "favor_party": "employer",
            "favor_reason": "支持单位", "claims": ["双倍工资"], "outcomes": ["驳回"],
            "case_detail": {"claim_items": [{"claim": "双倍工资", "citation": "《劳动合同法》第八十二条"}]},
        },
    ]
    res = await LawGraphService(_FakeRepo(docs)).build_graph()
    assert len(res.laws) == 1
    assert res.laws[0].favor_stats.model_dump() == {"employee": 1, "employer": 1, "partial": 0, "unknown": 0}
    assert len(res.cases) == 2
    assert len(res.edges) == 2
    assert {e.doc_id for e in res.edges} == {d1, d2}


# ------------------------------ TC-03 ------------------------------

def test_tc03_auth_and_query_param_bounds() -> None:
    app.dependency_overrides[get_rag_repo] = lambda: _FakeRepo([])
    token = create_access_token(AuthContext(user_id=uuid4(), username="tester", role="user", groups=["public"]))
    headers = {"Authorization": f"Bearer {token}"}
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/rag/law-graph").status_code == 401
            assert client.get("/api/v1/rag/law-graph?limit_laws=0", headers=headers).status_code == 422
            assert client.get("/api/v1/rag/law-graph?limit_laws=100", headers=headers).status_code == 422
            ok = client.get("/api/v1/rag/law-graph?limit_laws=12&limit_cases=20", headers=headers)
            assert ok.status_code == 200
            body = ok.json()
            assert set(body.keys()) == {"laws", "cases", "edges"}
    finally:
        app.dependency_overrides.clear()


# ------------------------------ TC-04 ------------------------------

@pytest.mark.asyncio
async def test_tc04_empty_repo_and_empty_case_detail_fallback() -> None:
    empty_res = await LawGraphService(_FakeRepo([])).build_graph()
    assert empty_res.laws == [] and empty_res.cases == [] and empty_res.edges == []

    no_detail_docs = [
        {"id": uuid4(), "file_name": "无抽取案例.md", "status": "READY", "favor_party": "unknown", "case_detail": {}}
    ]
    res2 = await LawGraphService(_FakeRepo(no_detail_docs)).build_graph()
    assert res2.laws == [] and res2.cases == [] and res2.edges == []


# ------------------------------ TC-05 ------------------------------

def test_tc05_200_line_guard_and_frontend_files() -> None:
    py_offenders = [
        f"{p.relative_to(BACKEND)}={len(p.read_text(encoding='utf-8').splitlines())}"
        for p in (BACKEND / "src").rglob("*.py")
        if len(p.read_text(encoding="utf-8").splitlines()) > 200
    ]
    assert not py_offenders, f"后端超 200 行红线: {py_offenders}"

    fe_files = [
        FRONTEND / "src" / "api" / "lawGraphClient.ts",
        FRONTEND / "src" / "components" / "LawCaseGraphView.vue",
        FRONTEND / "src" / "views" / "RagWorkspaceView.vue",
    ]
    fe_offenders = [
        f"{p.relative_to(FRONTEND)}={len(p.read_text(encoding='utf-8').splitlines())}"
        for p in fe_files
        if len(p.read_text(encoding="utf-8").splitlines()) > 200
    ]
    assert not fe_offenders, f"前端超 200 行红线: {fe_offenders}"
