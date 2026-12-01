"""RAG 双路检索（向量 + BM25 RRF）、Trace 与测试集接口冒烟测试。"""

from uuid import uuid4

from fastapi.testclient import TestClient

from src.api.deps import create_access_token, get_eval_repo, get_rag_repo, get_rag_service
from src.infra.tokenizer import tokenize_for_bm25
from src.main import app
from src.schemas.auth import AuthContext
from src.schemas.rag import AskRequest, AskResponse, RetrieveResponse, SourceChunk, TraceStep


class _FakeRagRepo:
    async def list_documents(self):
        return [{
            "id": uuid4(), "file_name": "labor_law.md", "file_size": 8192,
            "status": "READY", "total_chunks": 8, "processed_chunks": 8, "error_msg": "",
        }]


class _FakeEvalRepo:
    async def list_cases(self):
        return []


class _FakeRagService:
    async def retrieve(self, payload: AskRequest) -> RetrieveResponse:
        return RetrieveResponse(
            query=payload.question, search_mode=payload.search_mode, provider="mock", elapsed_ms=6,
            traces=[TraceStep(step="1_embedding", title="向量编码", elapsed_ms=2, detail={"dimension": 1024})],
            sources=[SourceChunk(
                chunk_id=uuid4(), doc_id=uuid4(), file_name="labor_law.md", chunk_index=2,
                score=0.0328, vector_score=0.81, vector_rank=1, bm25_score=0.45, bm25_rank=1, content="第47条经济补偿",
            )],
        )

    async def ask(self, payload: AskRequest) -> AskResponse:
        res = await self.retrieve(payload)
        return AskResponse(
            answer="模拟回答", search_mode=res.search_mode, provider="mock",
            elapsed_ms=6, traces=res.traces, sources=res.sources,
        )


def test_bm25_tokenizer_cjk_and_ascii() -> None:
    toks = tokenize_for_bm25("第47条 经济补偿金 N+1").split()
    assert "47" in toks
    assert "经济" in toks
    assert "补偿" in toks


def test_rag_trace_and_eval_routes() -> None:
    app.dependency_overrides[get_rag_repo] = lambda: _FakeRagRepo()
    app.dependency_overrides[get_eval_repo] = lambda: _FakeEvalRepo()
    app.dependency_overrides[get_rag_service] = lambda: _FakeRagService()
    token = create_access_token(AuthContext(user_id=uuid4(), username="tester", role="admin", groups=["public"]))
    headers = {"Authorization": f"Bearer {token}"}

    client = TestClient(app)
    res = client.post("/api/v1/rag/retrieve", headers=headers, json={"question": "第47条赔偿", "search_mode": "hybrid"})
    assert res.status_code == 200
    body = res.json()
    assert body["search_mode"] == "hybrid"
    assert len(body["traces"]) == 1
    assert body["sources"][0]["vector_rank"] == 1
    assert client.get("/api/v1/rag/eval/cases", headers=headers).status_code == 200
    app.dependency_overrides.clear()
