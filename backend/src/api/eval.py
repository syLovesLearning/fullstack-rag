"""RAG 测试集维护与批量命中率评测路由。"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from src.api.deps import get_current_auth, get_eval_repo, get_eval_service, require_writable
from src.repositories.eval_repo import EvalRepo
from src.schemas.auth import AuthContext
from src.schemas.rag import EvalCaseCreate, EvalCaseOut, EvalCaseUpdate, EvalGenerateRequest
from src.services.eval_service import EvalService

router = APIRouter(prefix="/api/v1/rag/eval", tags=["rag-eval"])


@router.get("/cases", response_model=list[EvalCaseOut])
async def list_eval_cases(
    _auth: AuthContext = Depends(get_current_auth),
    repo: EvalRepo = Depends(get_eval_repo),
) -> list[EvalCaseOut]:
    return [EvalCaseOut(**r) for r in await repo.list_cases()]


@router.post("/cases", response_model=EvalCaseOut)
async def create_eval_case(
    payload: EvalCaseCreate,
    _auth: AuthContext = Depends(require_writable),
    repo: EvalRepo = Depends(get_eval_repo),
) -> EvalCaseOut:
    extra = {"context_history": payload.context_history} if payload.context_history else {}
    row = await repo.create_case(
        question=payload.question,
        expected_keyword=payload.expected_keyword,
        expected_answer=payload.expected_answer,
        source_doc_id=payload.source_doc_id,
        source_chunk_idx=payload.source_chunk_idx,
        category=payload.category,
        **extra,
    )
    return EvalCaseOut(**row)


@router.put("/cases/{case_id}", response_model=EvalCaseOut)
async def update_eval_case(
    case_id: UUID,
    payload: EvalCaseUpdate,
    _auth: AuthContext = Depends(require_writable),
    repo: EvalRepo = Depends(get_eval_repo),
) -> EvalCaseOut:
    row = await repo.update_case(
        case_id, payload.question, payload.expected_keyword, payload.expected_answer,
        payload.category, payload.context_history,
    )
    if not row:
        raise HTTPException(status_code=404, detail="测试用例不存在")
    return EvalCaseOut(**row)


@router.delete("/cases/{case_id}")
async def delete_eval_case(
    case_id: UUID,
    _auth: AuthContext = Depends(require_writable),
    repo: EvalRepo = Depends(get_eval_repo),
) -> dict[str, bool]:
    if not await repo.delete_case(case_id):
        raise HTTPException(status_code=404, detail="测试用例不存在")
    return {"deleted": True}


@router.post("/generate", response_model=list[EvalCaseOut])
async def generate_eval_cases(
    payload: EvalGenerateRequest,
    _auth: AuthContext = Depends(require_writable),
    service: EvalService = Depends(get_eval_service),
) -> list[EvalCaseOut]:
    return await service.generate_cases(payload.doc_id, payload.count)


@router.post("/run")
async def run_eval_suite(
    search_mode: str = Query(default="hybrid"),
    top_k: int = Query(default=5, ge=1, le=20),
    with_faithfulness: bool = Query(default=False),
    _auth: AuthContext = Depends(get_current_auth),
    service: EvalService = Depends(get_eval_service),
) -> dict:
    return await service.run_all(search_mode=search_mode, top_k=top_k, with_faithfulness=with_faithfulness)
