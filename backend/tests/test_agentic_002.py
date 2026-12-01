"""002 Agentic RAG — 不可篡改考卷（TC-01 ~ TC-06）。

契约来源：docs/backlog/002_agentic_rag_refusal_and_mcp.md 第 4 节。
- TC-01 多轮指代改写（离线规则降级）
- TC-02 低分拒答且不触发回答 LLM HTTP
- TC-03 高分放行 & 默认阈值兼容
- TC-04 低分自动 MCP 兜底（命中即解除拒答）
- TC-05 min_score 越界校验（对应 422）
- TC-06 200 行红线 & 零回归静态门禁（全量测试由 `make test` 验证）
"""

import ast
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.config import settings
from src.schemas.rag import AskRequest
from src.services.rag_agent_helpers import compute_max_relevance, should_refuse
from src.services.rag_service import RagService

REFUSAL_PREFIX = "未在本地知识库中检索到足够相关的法条或案例"

BACKEND = Path(__file__).resolve().parents[1]
SRC_DIR = BACKEND / "src"
TEST_DIR = BACKEND / "tests"


# ------------------------------ 测试替身 ------------------------------

class _RecordingEmbed:
    """记录实际用于检索的查询，验证改写词驱动检索。"""

    def __init__(self) -> None:
        self.embedded_queries: list[str] = []

    async def aget_query_embedding(self, query: str) -> list[float]:
        self.embedded_queries.append(query)
        return [0.1] * 8


class _FakeRepo:
    """只放行向量通道；BM25 / 法条通道 / 关联通道恒空，使 max_relevance 可控。"""

    def __init__(self, vector_score: float) -> None:
        self.vector_score = vector_score

    async def search_vector(self, vec, limit, doc_ids=None):
        return [{
            "chunk_id": uuid4(), "doc_id": uuid4(), "file_name": "测试文档.md",
            "chunk_index": 0, "score": self.vector_score, "content": "这是用于测试相关性判定的本地知识库片段。",
        }]

    async def search_bm25(self, query, limit, doc_ids=None):
        return []

    async def search_law_chunks(self, q_vec, bm25_query, limit=3, doc_ids=None):
        return []

    async def search_cases_by_articles(self, patterns, limit, doc_ids=None):
        return []


class _RecordingHttp:
    """回答模型的 HTTP 入口；002 护栏场景下一次都不应被调用。"""

    def __init__(self) -> None:
        self.posts: list[str] = []

    async def post(self, url, **kwargs):
        self.posts.append(url)
        raise AssertionError(f"低分拒答/纯检索模式下不应发起回答 LLM HTTP 请求: {url}")


class _FakePkulaw:
    def __init__(self, items: list[dict]) -> None:
        self.items = items
        self.calls: list[tuple] = []

    async def search_laws(self, query, top_k=5, override_token=None):
        self.calls.append((query, top_k, override_token))
        return {"items": self.items, "error": None}


def _pku_item() -> dict:
    return {
        "rank": 1, "title": "中华人民共和国劳动合同法 第八十二条",
        "meta": "法律", "citation": "",
        "content": "用人单位自用工之日起超过一个月不满一年未与劳动者订立书面劳动合同的，应当向劳动者每月支付二倍的工资。",
    }


def _service(vector_score: float, monkeypatch, llm: bool = False) -> tuple[RagService, _RecordingEmbed, _RecordingHttp]:
    if llm:
        monkeypatch.setattr(settings, "llm_mode", "llm")
        monkeypatch.setattr(settings, "llm_api_key", "sk-test-real")
    else:
        monkeypatch.setattr(settings, "llm_mode", "retrieve_only")
        monkeypatch.setattr(settings, "llm_api_key", "your_api_key")
    embed = _RecordingEmbed()
    http = _RecordingHttp()
    return RagService(_FakeRepo(vector_score), embed, http), embed, http


# ------------------------------ TC-01 ------------------------------

@pytest.mark.asyncio
async def test_tc01_multiturn_coreference_rewrite_offline_rule(monkeypatch) -> None:
    svc, embed, _ = _service(0.8, monkeypatch)
    history = [{"role": "user", "content": "未签劳动合同的赔偿标准"}]
    payload = AskRequest(
        question="那双倍工资最多赔几个月？", search_mode="vector", history=history,
    )
    res = await svc.retrieve(payload)

    assert res.rewritten_query is not None
    assert "未签劳动合同的赔偿标准" in res.rewritten_query
    assert "双倍工资" in res.rewritten_query
    assert any(step.step == "0_query_rewrite" for step in res.traces)
    # 改写词真实驱动后续检索（原句不再进入向量编码）
    assert embed.embedded_queries == [res.rewritten_query]
    assert res.rewritten_query != payload.question


# ------------------------------ TC-02 ------------------------------

@pytest.mark.asyncio
async def test_tc02_low_score_refuses_without_answer_llm(monkeypatch) -> None:
    # 即使配置成 llm 模式，低分也必须在调用回答模型前短路
    svc, _, http = _service(0.18, monkeypatch, llm=True)
    payload = AskRequest(question="某无关问题", search_mode="vector", min_score=0.5)
    res = await svc.ask(payload)

    assert res.refused is True
    assert res.answer.startswith(REFUSAL_PREFIX)
    assert http.posts == []  # 不触发回答 LLM HTTP 请求
    assert any(step.step == "4.5_score_guard" for step in res.traces)


# ------------------------------ TC-03 ------------------------------

@pytest.mark.asyncio
async def test_tc03_high_score_and_default_threshold_pass(monkeypatch) -> None:
    # ① 阈值 0.5，最高 vector_score 0.72 → 放行
    svc_hi, _, _ = _service(0.72, monkeypatch)
    r_hi = await svc_hi.retrieve(AskRequest(question="高分问题", search_mode="vector", min_score=0.5))
    assert r_hi.refused is False and len(r_hi.sources) == 1
    a_hi = await svc_hi.ask(AskRequest(question="高分问题", search_mode="vector", min_score=0.5))
    assert a_hi.refused is False and not a_hi.answer.startswith(REFUSAL_PREFIX)

    # ② 默认 min_score=0.0，哪怕仅 0.05 也放行（向后兼容）
    svc_lo, _, _ = _service(0.05, monkeypatch)
    r_lo = await svc_lo.retrieve(AskRequest(question="低分问题", search_mode="vector"))
    assert r_lo.refused is False and len(r_lo.sources) == 1
    a_lo = await svc_lo.ask(AskRequest(question="低分问题", search_mode="vector"))
    assert a_lo.refused is False and a_lo.answer


# ------------------------------ TC-04 ------------------------------

@pytest.mark.asyncio
async def test_tc04_low_score_auto_mcp_fallback_rescues(monkeypatch) -> None:
    svc, _, _ = _service(0.12, monkeypatch)
    fake_pku = _FakePkulaw([_pku_item()])
    svc._pkulaw = fake_pku
    payload = AskRequest(
        question="二倍工资上限", search_mode="vector",
        min_score=0.5, auto_mcp_fallback=True,
    )
    res = await svc.retrieve(payload)

    assert res.mcp_fallback_triggered is True
    assert len(res.pkulaw_sources) == 1
    assert any(step.step == "5_pkulaw_mcp_fallback" for step in res.traces)
    assert res.refused is False  # MCP 命中有效条目 → 解除拒答
    assert len(fake_pku.calls) == 1

    ans = await svc.ask(payload)
    assert ans.refused is False
    assert "已自动触发北大法宝 MCP 补查" in ans.answer


# ------------------------------ TC-04（Review 修订：llm 模式请求体含改写词 + MCP 法条正文） ------------------------------

class _FakeHttpResp:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class _CapturingHttp:
    """同时承接「改写 LLM」与「回答 LLM」两次调用，并捕获回答请求体。"""

    def __init__(self) -> None:
        self.answer_body: dict | None = None

    async def post(self, url, **kwargs):
        body = kwargs["json"]
        is_answer = any(m.get("role") == "system" for m in body["messages"])
        if is_answer:
            self.answer_body = body
            return _FakeHttpResp({"choices": [{"message": {"content": "依据补查法条，二倍工资最多支付十一个月。"}}]})
        # 改写请求：返回含历史主语 + 当前追问的独立检索句
        return _FakeHttpResp({"choices": [{"message": {"content": "未签劳动合同的赔偿标准 双倍工资最多赔几个月"}}]})


@pytest.mark.asyncio
async def test_tc04b_llm_fallback_body_contains_rewrite_and_mcp_text(monkeypatch) -> None:
    monkeypatch.setattr(settings, "llm_mode", "llm")
    monkeypatch.setattr(settings, "llm_api_key", "sk-test-real")
    http = _CapturingHttp()
    svc = RagService(_FakeRepo(0.12), _RecordingEmbed(), http)
    svc._pkulaw = _FakePkulaw([_pku_item()])
    payload = AskRequest(
        question="那双倍工资最多赔几个月？", search_mode="vector",
        history=[{"role": "user", "content": "未签劳动合同的赔偿标准"}],
        min_score=0.5, auto_mcp_fallback=True,
    )

    res = await svc.ask(payload)

    assert res.mcp_fallback_triggered is True and res.refused is False
    assert res.answer.startswith("本地知识库相关性低于阈值，已自动触发北大法宝 MCP 补查")
    assert http.answer_body is not None
    user_content = next(m["content"] for m in http.answer_body["messages"] if m["role"] == "user")
    # 发给回答 LLM 的是改写词（含历史主语与当前问题），不是原始指代词短句
    assert "未签劳动合同的赔偿标准" in user_content and "双倍工资" in user_content
    assert "那双倍工资最多赔几个月" not in user_content
    # MCP 补查到的法条正文以 [MCP1] 出处拼入同一请求体
    assert "[MCP1]" in user_content and "每月支付二倍的工资" in user_content

    # 全仓源码仍须 <= 200 行
    offenders = [
        str(p.relative_to(BACKEND))
        for p in SRC_DIR.rglob("*.py")
        if len(p.read_text(encoding="utf-8").splitlines()) > 200
    ]
    assert not offenders, f"超 200 行红线文件: {offenders}"


# ------------------------------ TC-05 ------------------------------

def test_tc05_min_score_bounds_validation() -> None:
    AskRequest(question="测试", min_score=0.0)
    AskRequest(question="测试", min_score=1.0)
    with pytest.raises(ValidationError):
        AskRequest(question="测试", min_score=1.5)
    with pytest.raises(ValidationError):
        AskRequest(question="测试", min_score=-0.1)


# ------------------------------ 纯函数数学约定（守卫 RRF 误判） ------------------------------

def test_relevance_uses_vector_score_not_rrf() -> None:
    from src.schemas.rag import SourceChunk

    chunks = [SourceChunk(
        chunk_id=uuid4(), doc_id=uuid4(), file_name="x.md", chunk_index=0,
        score=0.0164, vector_score=0.18, content="c",
    )]
    assert compute_max_relevance(chunks) == 0.18
    below, max_rel = should_refuse(chunks, 0.5)
    assert below is True and max_rel == 0.18
    pure_bm25 = [SourceChunk(
        chunk_id=uuid4(), doc_id=uuid4(), file_name="x.md", chunk_index=0,
        score=2.5, vector_score=None, content="c",
    )]
    assert compute_max_relevance(pure_bm25) == 2.5


# ------------------------------ TC-06 ------------------------------

def test_tc06_all_src_files_within_200_lines_and_legacy_intact() -> None:
    offenders: list[str] = []
    for py in SRC_DIR.rglob("*.py"):
        n = len(py.read_text(encoding="utf-8").splitlines())
        if n > 200:
            offenders.append(f"{py.relative_to(BACKEND)}={n}")
    assert not offenders, f"超 200 行红线文件: {offenders}"

    for rel in (
        "schemas/rag.py", "services/rag_service.py", "services/rag_agent_helpers.py",
    ):
        assert len((SRC_DIR / rel).read_text(encoding="utf-8").splitlines()) <= 200

    # 旧测试零删改守护：四个旧文件测试函数数量必须与 001A 基线一致（共 35）
    expected = {
        "test_unit_core.py": 18, "test_api_routes.py": 9,
        "test_repo_db.py": 6, "test_api_smoke.py": 2,
    }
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
