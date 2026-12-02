"""RAG 路由：大文件流式上传、切片检视、召回命中测试与问答（MCP 路由见 rag_mcp.py）。"""

import hashlib
import inspect
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse

from src.api.deps import get_current_auth, get_ingest_service, get_rag_repo, get_rag_service, require_writable
from src.config import settings
from src.repositories.rag_repo import RagRepo
from src.schemas.auth import AuthContext
from src.schemas.rag import AskRequest, AskResponse, ChunkItem, DocumentOut, PagedDocumentsOut, RetrieveResponse
from src.services.ingest_service import IngestService
from src.services.rag_service import RagService
from src.services.rag_stream_service import stream_ask

router = APIRouter(prefix="/api/v1/rag", tags=["rag"])


def _user_groups(auth: AuthContext) -> list[str] | None:
    return None if auth.role == "admin" else auth.groups


def _groups_kw(method: object, groups: list[str] | None) -> dict[str, list[str]]:
    if groups is not None and "user_groups" in inspect.signature(method).parameters:
        return {"user_groups": groups}
    return {}


class _GroupScopedRagService:
    def __init__(self, service: object, groups: list[str]) -> None:
        self._service = service
        self._groups = groups

    def __getattr__(self, name: str):
        return getattr(self._service, name)

    async def retrieve(self, payload: AskRequest):
        return await self._service.retrieve(payload, **_groups_kw(self._service.retrieve, self._groups))


@router.get("/documents", response_model=list[DocumentOut] | PagedDocumentsOut)
async def list_documents(
    page: int | None = Query(default=None, ge=1), page_size: int = Query(default=20, ge=1, le=100),
    keyword: str = Query(default=""), doc_type: str = Query(default="all"),
    auth: AuthContext = Depends(get_current_auth), repo: RagRepo = Depends(get_rag_repo),
) -> list[DocumentOut] | PagedDocumentsOut:
    groups = _user_groups(auth)
    if page is None:
        rows = await repo.list_documents(**_groups_kw(repo.list_documents, groups))
        return [DocumentOut(**r) for r in rows]
    rows, total = await repo.list_documents_paged(
        page=page, page_size=page_size, keyword=keyword, doc_type=doc_type,
        **_groups_kw(repo.list_documents_paged, groups),
    )
    return PagedDocumentsOut(items=[DocumentOut(**r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/documents/{doc_id}/chunks", response_model=list[ChunkItem])
async def list_document_chunks(
    doc_id: UUID, limit: int = Query(default=100, ge=1, le=500), offset: int = Query(default=0, ge=0),
    _auth: AuthContext = Depends(get_current_auth), repo: RagRepo = Depends(get_rag_repo),
) -> list[ChunkItem]:
    return [ChunkItem(**r) for r in await repo.list_chunks(doc_id, limit=limit, offset=offset)]


@router.post("/documents/upload", response_model=DocumentOut)
async def upload_document(
    background_tasks: BackgroundTasks, file: UploadFile = File(...), groups: str = Form(default="public"),
    auth: AuthContext = Depends(require_writable), repo: RagRepo = Depends(get_rag_repo),
    ingest_service: IngestService = Depends(get_ingest_service),
) -> DocumentOut:
    visibility_groups = [g.strip() for g in groups.split(",") if g.strip()] or ["public"]
    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file.filename or "untitled.txt").name
    temp_path = upload_dir / f"tmp_{uuid4().hex}_{safe_name}"
    hasher = hashlib.sha256()
    total_size = 0
    try:
        with temp_path.open("wb") as out:
            while chunk := await file.read(1024 * 1024):
                total_size += len(chunk)
                hasher.update(chunk)
                out.write(chunk)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    if total_size == 0:
        temp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="上传文件为空")
    file_hash = hasher.hexdigest()
    existing = await repo.get_by_hash(file_hash)
    if existing and existing["status"] in ("READY", "PROCESSING"):
        temp_path.unlink(missing_ok=True)
        return DocumentOut(**existing)
    doc = existing if existing else await repo.create_document(
        safe_name, file_hash, total_size, auth.user_id, visibility_groups=visibility_groups,
    )
    final_path = upload_dir / f"{doc['id']}_{safe_name}"
    temp_path.replace(final_path)
    background_tasks.add_task(ingest_service.process_file, doc["id"], final_path)
    return DocumentOut(**{**doc, "status": "PENDING", "error_msg": ""})


@router.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: UUID, _auth: AuthContext = Depends(require_writable), repo: RagRepo = Depends(get_rag_repo),
) -> dict[str, bool]:
    if not await repo.delete_document(doc_id):
        raise HTTPException(status_code=404, detail="文档不存在")
    return {"deleted": True}


@router.post("/retrieve", response_model=RetrieveResponse)
async def retrieve_chunks(
    payload: AskRequest, auth: AuthContext = Depends(get_current_auth), rag_service: RagService = Depends(get_rag_service),
) -> RetrieveResponse:
    groups = _user_groups(auth)
    return await rag_service.retrieve(payload, **_groups_kw(rag_service.retrieve, groups))


@router.post("/ask", response_model=AskResponse)
async def ask_question(
    payload: AskRequest, auth: AuthContext = Depends(get_current_auth), rag_service: RagService = Depends(get_rag_service),
) -> AskResponse:
    groups = _user_groups(auth)
    return await rag_service.ask(payload, **_groups_kw(rag_service.ask, groups))


@router.post("/ask/stream")
async def ask_question_stream(
    payload: AskRequest, auth: AuthContext = Depends(get_current_auth), rag_service: RagService = Depends(get_rag_service),
) -> StreamingResponse:
    groups = _user_groups(auth)
    scoped = rag_service if groups is None else _GroupScopedRagService(rag_service, groups)
    return StreamingResponse(stream_ask(scoped, payload), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
