"""014b API 分组隔离接线 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。"""

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.api.deps import create_access_token, get_rag_repo, get_rag_service
from src.main import app
from src.schemas.auth import AuthContext
from src.schemas.rag import AskRequest, RetrieveResponse
from src.services.rag_service import RagService

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"


def _doc(name: str, groups: list[str]) -> dict:
    return {
        "id": uuid4(), "file_name": name, "file_size": 10, "status": "READY",
        "total_chunks": 1, "processed_chunks": 1, "error_msg": "", "claims": [], "outcomes": [],
        "favor_party": "unknown", "favor_reason": "", "case_detail": {}, "created_at": None,
        "visibility_groups": groups,
    }


class _FakeRagRepo:
    def __init__(self) -> None:
        self.docs = [_doc("(2024)hr秘案.md", ["hr"]), _doc("L014b_public.md", ["public"])]
        self.calls: list[list[str] | None] = []

    async def list_documents(self, user_groups: list[str] | None = None) -> list[dict]:
        self.calls.append(user_groups)
        if user_groups is None:
            return self.docs
        return [d for d in self.docs if set(d["visibility_groups"]) & set(user_groups)]


class _FakeRagService:
    def __init__(self) -> None:
        self.calls: list[list[str] | None] = []

    async def retrieve(self, payload: AskRequest, user_groups: list[str] | None = None) -> RetrieveResponse:
        self.calls.append(user_groups)
        return RetrieveResponse(query=payload.question, search_mode=payload.search_mode,
                                provider="fake", elapsed_ms=1, traces=[], sources=[])


class _SearchRepo:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        row = {"chunk_id": uuid4(), "doc_id": uuid4(), "file_name": "L014b_public.md",
               "chunk_index": 0, "score": 0.9, "content": "《劳动合同法》第四十七条 经济补偿"}
        self.row = row

    async def search_vector(self, vec, limit, doc_ids=None, user_groups=None):
        self.calls.append(("vector", user_groups))
        return [self.row]

    async def search_bm25(self, query, limit, doc_ids=None, user_groups=None):
        self.calls.append(("bm25", user_groups))
        return []

    async def search_law_chunks(self, vec, query, limit=3, doc_ids=None, user_groups=None):
        self.calls.append(("law", user_groups))
        return [self.row]

    async def search_cases_by_articles(self, patterns, limit, doc_ids=None, user_groups=None):
        self.calls.append(("cases", user_groups))
        return []


class _FakeEmbed:
    async def aget_query_embedding(self, question: str) -> list[float]:
        return [1.0] + [0.0] * 1023


@pytest.fixture
def overrides():
    repo, svc = _FakeRagRepo(), _FakeRagService()
    app.dependency_overrides[get_rag_repo] = lambda: repo
    app.dependency_overrides[get_rag_service] = lambda: svc
    yield repo, svc
    app.dependency_overrides.clear()


def _headers(role: str) -> dict[str, str]:
    auth = AuthContext(user_id=uuid4(), username="tester", role=role, groups=["public"])
    return {"Authorization": f"Bearer {create_access_token(auth)}"}


# ------------------------------ TC-01 ------------------------------

@pytest.mark.asyncio
async def test_tc01_non_admin_group_isolation(overrides) -> None:
    repo, svc = overrides
    client = TestClient(app)
    docs = client.get("/api/v1/rag/documents", headers=_headers("user"))
    assert docs.status_code == 200
    assert [d["file_name"] for d in docs.json()] == ["L014b_public.md"], "TC-01 非 admin 不得见 hr 文档"
    assert repo.calls == [["public"]], "TC-01 文档列表必须透传 ['public']"

    res = client.post("/api/v1/rag/retrieve", headers=_headers("user"),
                      json={"question": "经济补偿", "search_mode": "hybrid"})
    assert res.status_code == 200 and svc.calls == [["public"]], "TC-01 检索必须透传 ['public']"

    search_repo = _SearchRepo()
    payload = AskRequest(question="《劳动合同法》第四十七条 经济补偿怎么算", search_mode="hybrid")
    await RagService(search_repo, _FakeEmbed(), object()).retrieve(payload, ["public"])
    assert {name for name, _ in search_repo.calls} == {"vector", "bm25", "law", "cases"}
    assert all(groups == ["public"] for _, groups in search_repo.calls), "TC-01 四路检索均必须按 public 过滤"


# ------------------------------ TC-02 ------------------------------

def test_tc02_admin_sees_all_groups(overrides) -> None:
    repo, svc = overrides
    client = TestClient(app)
    docs = client.get("/api/v1/rag/documents", headers=_headers("admin"))
    assert docs.status_code == 200
    assert {d["file_name"] for d in docs.json()} == {"(2024)hr秘案.md", "L014b_public.md"}
    assert repo.calls == [None], "TC-02 admin 文档列表必须以 user_groups=None 全库可见"

    res = client.post("/api/v1/rag/retrieve", headers=_headers("admin"),
                      json={"question": "经济补偿", "search_mode": "hybrid"})
    assert res.status_code == 200 and svc.calls == [None], "TC-02 admin 检索必须 user_groups=None"


# ------------------------------ TC-03 ------------------------------

def test_tc03_line_guards_and_mcp_routes_unchanged() -> None:
    routes: dict[tuple[str, str], str] = {}
    for item in app.routes:
        orig = getattr(item, "original_router", None)
        sub_routes = [(r.path, r) for r in orig.routes] if orig is not None else [(getattr(item, "path", ""), item)]
        for full_path, route in sub_routes:
            for method in getattr(route, "methods", []):
                if method != "HEAD":
                    routes[(method, full_path)] = route.endpoint.__module__
    expected = {
        ("GET", "/api/v1/rag/pkulaw/status"),
        ("POST", "/api/v1/rag/mcp/post"),
        ("POST", "/api/v1/rag/mcp/fetch"),
    }
    assert expected <= routes.keys(), "TC-03 原 MCP 路径不得漂移"
    assert all(routes[key] == "src.api.rag_mcp" for key in expected), "TC-03 MCP handler 必须迁到 rag_mcp.py"
    limits = {"src/services/rag_service.py": 185, "src/api/rag.py": 200, "src/api/rag_mcp.py": 200}
    for rel, limit in limits.items():
        count = len((BACKEND / rel).read_text(encoding="utf-8").splitlines())
        assert count <= limit, f"TC-03 {rel} 行数超限: {count} > {limit}"
