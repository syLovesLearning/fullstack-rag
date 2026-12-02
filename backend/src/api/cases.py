"""案例结构化摘录（诉求-事实-法条-判定链、发起者、违法行为与诉讼成本）与法条→案例关联图谱接口。"""

import inspect
import json
import re
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from src.api.deps import get_current_auth, get_rag_repo, require_writable
from src.config import settings
from src.repositories.rag_repo import RagRepo
from src.schemas.auth import AuthContext
from src.schemas.compensation import CompensationRequest, CompensationResult
from src.schemas.law_graph import LawGraphResponse
from src.schemas.rag import DocumentOut
from src.services.compensation_service import estimate_compensation
from src.services.law_graph_service import LawGraphService

router = APIRouter(prefix="/api/v1/rag", tags=["rag-cases"])

_SYSTEM_PROMPT = (
    "你是中国劳动法裁判文书结构化抽取助手。请严格依据原文返回合法 JSON（不要 Markdown 代码块，严禁编造原文未提及的数字或法条）：\n"
    '{"initiator":"employee|employer|both|unknown",'
    '"claim_items":[{"claim":"具体诉求(含金额)","key_fact":"法院认定与该项最相关的客观事实(30字内)","citation":"适用法条(未提则空串)","verdict":"supported|partial|rejected|withdrawn","outcome":"该项最终判项与金额"}],'
    '"favor_party":"employee|employer|partial|unknown","favor_reason":"25字内说明胜败倾向依据",'
    '"illegal_party":"employer|employee|none","illegal_acts":["仅当法院明确认定构成违法/侵权时列具体行为，否则空数组"],'
    '"duration_months":null,"duration_note":"如2024-04仲裁至2024-11一审(未提则空串)",'
    '"hearing_count":null,"court_fee":"如案件受理费10元由公司负担(未提则空串)"}'
)


class _GroupScopedRepo:
    def __init__(self, repo: object, groups: list[str]) -> None:
        self._repo = repo
        self._groups = groups

    def __getattr__(self, name: str):
        return getattr(self._repo, name)

    async def list_documents(self) -> list[dict]:
        method = self._repo.list_documents
        if "user_groups" in inspect.signature(method).parameters:
            return await method(user_groups=self._groups)
        return await method()


def _normalize(obj: dict) -> tuple[list[str], list[str], str, str, dict]:
    claim_items = []
    for it in (obj.get("claim_items") or [])[:8]:
        if isinstance(it, dict) and str(it.get("claim", "")).strip():
            v = str(it.get("verdict", "unknown")).strip()
            claim_items.append({
                "claim": str(it.get("claim", "")).strip()[:120],
                "key_fact": str(it.get("key_fact", "")).strip()[:120],
                "citation": str(it.get("citation", "")).strip()[:80],
                "verdict": v if v in ("supported", "partial", "rejected", "withdrawn") else "unknown",
                "outcome": str(it.get("outcome", "")).strip()[:120],
            })
    favor = str(obj.get("favor_party", "unknown")).strip()
    if favor not in ("employee", "employer", "partial", "unknown"):
        favor = "unknown"
    initiator = str(obj.get("initiator", "unknown")).strip()
    illegal_party = str(obj.get("illegal_party", "none")).strip()
    detail = {
        "initiator": initiator if initiator in ("employee", "employer", "both", "unknown") else "unknown",
        "claim_items": claim_items,
        "illegal_party": illegal_party if illegal_party in ("employer", "employee", "none") else "none",
        "illegal_acts": [str(x).strip()[:100] for x in (obj.get("illegal_acts") or []) if str(x).strip()][:5],
        "duration_months": obj.get("duration_months") if isinstance(obj.get("duration_months"), (int, float)) else None,
        "duration_note": str(obj.get("duration_note", "")).strip()[:80],
        "hearing_count": obj.get("hearing_count") if isinstance(obj.get("hearing_count"), int) else None,
        "court_fee": str(obj.get("court_fee", "")).strip()[:80],
    }
    return [x["claim"] for x in claim_items], [x["outcome"] for x in claim_items if x["outcome"]], favor, str(obj.get("favor_reason", "")).strip()[:200], detail


@router.post("/compensation/estimate", response_model=CompensationResult)
async def estimate_compensation_endpoint(
    payload: CompensationRequest,
    _auth: AuthContext = Depends(get_current_auth),
) -> CompensationResult:
    """010：确定性赔偿试算（纯规则，不调用 LLM / 数据库）。"""
    return estimate_compensation(payload)


@router.get("/law-graph", response_model=LawGraphResponse)
async def get_law_graph(
    limit_laws: int = Query(default=12, ge=1, le=50),
    limit_cases: int = Query(default=20, ge=1, le=100),
    auth: AuthContext = Depends(get_current_auth),
    repo: RagRepo = Depends(get_rag_repo),
) -> LawGraphResponse:
    scoped = repo if auth.role == "admin" else _GroupScopedRepo(repo, auth.groups)
    return await LawGraphService(scoped).build_graph(limit_laws=limit_laws, limit_cases=limit_cases)


@router.post("/documents/{doc_id}/reextract", response_model=DocumentOut)
async def reextract_document(
    doc_id: UUID,
    request: Request,
    model: str = Query(default="glm-5.3-flash"),
    _auth: AuthContext = Depends(require_writable),
    repo: RagRepo = Depends(get_rag_repo),
) -> DocumentOut:
    doc = await repo.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    chunks = await repo.list_chunks(doc_id, limit=80, offset=0)
    if not chunks:
        raise HTTPException(status_code=400, detail="该文档暂无可用切片，请先在本地重跑 ingest_dir.py 入库")
    if not settings.llm_api_key or settings.llm_api_key == "your_api_key":
        raise HTTPException(status_code=400, detail="未配置有效的 LLM_API_KEY")

    full_text = "\n\n".join(c["content"] for c in chunks)
    snippet = full_text[:2000] + "\n...\n" + full_text[-1800:] if len(full_text) > 3800 else full_text

    http: httpx.AsyncClient = request.app.state.http_client
    resp = await http.post(
        f"{settings.llm_base_url.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {settings.llm_api_key}"},
        json={"model": model, "temperature": 0.1, "messages": [{"role": "system", "content": _SYSTEM_PROMPT}, {"role": "user", "content": f"文件名：{doc['file_name']}\n\n{snippet}"}]},
        timeout=75.0,
    )
    resp.raise_for_status()
    m = re.search(r"\{.*\}", resp.json()["choices"][0]["message"]["content"], re.S)
    if not m:
        raise HTTPException(status_code=502, detail="模型返回非 JSON 格式，请重试")

    claims, outcomes, favor, reason, detail = _normalize(json.loads(m.group(0)))
    await repo.update_case_extract(doc_id, claims, outcomes, favor, reason, detail)
    updated = await repo.get_document(doc_id)
    assert updated is not None
    return DocumentOut(**updated)
