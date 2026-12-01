"""接口冒烟测试：路由装配、鉴权、请求校验与响应结构（依赖注入 fake，不依赖数据库）。"""
from uuid import uuid4

from fastapi.testclient import TestClient

from src.api.deps import (
    create_access_token, get_eval_repo, get_ingest_service, get_pkulaw_client,
    get_rag_repo, get_rag_service, get_user_repo,
)
from src.main import app
from src.schemas.auth import AuthContext
from src.schemas.rag import AskRequest, AskResponse, RetrieveResponse


class _FakeUserRepo:
    async def get_or_create_dev_user(self, username, role="admin", groups=None):
        return {"id": uuid4(), "username": username, "role": role, "groups": groups or ["public"], "is_active": True}


class _FakeRagRepo:
    async def list_documents(self):
        return []


class _FakeEvalRepo:
    async def list_cases(self):
        return []

    async def create_case(self, question, expected_keyword="", expected_answer="", source_doc_id=None, source_chunk_idx=None, category="manual"):
        return {
            "id": uuid4(), "question": question, "expected_keyword": expected_keyword,
            "expected_answer": expected_answer, "source_doc_id": source_doc_id,
            "source_chunk_idx": source_chunk_idx, "category": category,
            "last_hit": None, "last_rank": None, "last_score": None, "created_at": None,
        }


class _FakeRagService:
    async def retrieve(self, payload: AskRequest) -> RetrieveResponse:
        return RetrieveResponse(
            query=payload.question, search_mode=payload.search_mode, provider="mock",
            elapsed_ms=1, traces=[], sources=[],
        )

    async def ask(self, payload: AskRequest) -> AskResponse:
        return AskResponse(
            answer="模拟回答", query=payload.question, search_mode=payload.search_mode,
            provider="mock", elapsed_ms=1, traces=[], sources=[],
        )


class _FakePkulaw:
    async def fetch_data(self, **kwargs):
        return {"enabled": True, "endpoint": "", "tool_name": "t", "available_tools": [], "arguments_used": {}, "items": [], "raw_payload": None, "error": ""}

    async def post_mcp_raw(self, **kwargs):
        return {"ok": True, "endpoint": "", "method": kwargs.get("method", ""), "session_id": None, "items": [], "error": "", "data": None}


class _FakeIngest:
    async def process_file(self, doc_id, file_path):
        return None


def _install_overrides() -> None:
    app.dependency_overrides[get_user_repo] = lambda: _FakeUserRepo()
    app.dependency_overrides[get_rag_repo] = lambda: _FakeRagRepo()
    app.dependency_overrides[get_eval_repo] = lambda: _FakeEvalRepo()
    app.dependency_overrides[get_rag_service] = lambda: _FakeRagService()
    app.dependency_overrides[get_pkulaw_client] = lambda: _FakePkulaw()
    app.dependency_overrides[get_ingest_service] = lambda: _FakeIngest()


def _headers() -> dict:
    token = create_access_token(AuthContext(user_id=uuid4(), username="tester", role="admin", groups=["public"]))
    return {"Authorization": f"Bearer {token}"}


def test_health_no_auth() -> None:
    assert TestClient(app).get("/health").json() == {"status": "ok"}


def test_auth_mode() -> None:
    body = TestClient(app).get("/api/v1/auth/mode").json()
    assert body["env"] == "dev"
    assert body["require_passcode"] is False


def test_dev_login_and_me() -> None:
    _install_overrides()
    try:
        client = TestClient(app)
        r = client.post("/api/v1/auth/dev-login", json={"username": "t", "role": "admin", "groups": ["public"]})
        assert r.status_code == 200
        token = r.json()["access_token"]
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["username"] == "t"
    finally:
        app.dependency_overrides.clear()


def test_unauthorized_without_token() -> None:
    _install_overrides()
    try:
        assert TestClient(app).get("/api/v1/rag/documents").status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_retrieve_missing_question_422() -> None:
    _install_overrides()
    try:
        r = TestClient(app).post("/api/v1/rag/retrieve", headers=_headers(), json={"search_mode": "hybrid"})
        assert r.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_retrieve_and_ask_ok() -> None:
    _install_overrides()
    try:
        client = TestClient(app)
        h = _headers()
        rr = client.post("/api/v1/rag/retrieve", headers=h, json={"question": "裁员补偿", "search_mode": "vector"})
        assert rr.status_code == 200
        assert rr.json()["query"] == "裁员补偿"
        ar = client.post("/api/v1/rag/ask", headers=h, json={"question": "裁员补偿"})
        assert ar.status_code == 200
        assert ar.json()["query"] == "裁员补偿"  # 回归：/ask 曾因缺 query 而 500
        assert ar.json()["answer"]
    finally:
        app.dependency_overrides.clear()


def test_documents_list_ok() -> None:
    _install_overrides()
    try:
        assert TestClient(app).get("/api/v1/rag/documents", headers=_headers()).status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_eval_cases_list_and_create() -> None:
    _install_overrides()
    try:
        client = TestClient(app)
        h = _headers()
        assert client.get("/api/v1/rag/eval/cases", headers=h).status_code == 200
        r = client.post("/api/v1/rag/eval/cases", headers=h, json={"question": "什么是经济补偿？", "category": "经济补偿"})
        assert r.status_code == 200
        assert r.json()["question"] == "什么是经济补偿？"
    finally:
        app.dependency_overrides.clear()


def test_mcp_fetch_and_post_ok() -> None:
    _install_overrides()
    try:
        client = TestClient(app)
        h = _headers()
        r = client.post("/api/v1/rag/mcp/fetch", headers=h, json={"query": "经济性裁员", "top_k": 3})
        assert r.status_code == 200
        p = client.post("/api/v1/rag/mcp/post", headers=h, json={"method": "tools/list", "params": {}})
        assert p.status_code == 200
    finally:
        app.dependency_overrides.clear()