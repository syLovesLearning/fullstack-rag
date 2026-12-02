"""RAG 路由：大文件流式上传、切片检视、召回命中测试、MCP 文书/内容获取接口与问答。"""

import hashlib
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse

from src.api.deps import (
    get_current_auth, get_ingest_service, get_pkulaw_client, get_rag_repo, get_rag_service, require_writable,
)
from src.config import settings
from src.infra.pkulaw_mcp import PkulawMcpClient
from src.repositories.rag_repo import RagRepo
from src.schemas.auth import AuthContext
from src.schemas.rag import (
    AskRequest, AskResponse, ChunkItem, DocumentOut, McpFetchRequest, McpFetchResponse, McpRawPostRequest, PagedDocumentsOut, RetrieveResponse,
)
from src.services.ingest_service import IngestService
from src.services.rag_service import RagService
from src.services.rag_stream_service import stream_ask

router = APIRouter(prefix="/api/v1/rag", tags=["rag"])


@router.get("/pkulaw/status")
async def get_pkulaw_status(_auth: AuthContext = Depends(get_current_auth)) -> dict[str, str | bool]:
    tok = (settings.pkulaw_access_token or "").strip()
    return {"configured": bool(tok) and tok != "YOUR_ACCESS_TOKEN", "endpoint": settings.pkulaw_mcp_url}


@router.post("/mcp/post")
async def mcp_post_raw(
    payload: McpRawPostRequest,
    background_tasks: BackgroundTasks,
    auth: AuthContext = Depends(get_current_auth),
    pkulaw: PkulawMcpClient = Depends(get_pkulaw_client),
    repo: RagRepo = Depends(get_rag_repo),
    ingest_service: IngestService = Depends(get_ingest_service),
) -> dict:
    """通用 MCP POST 直连接口：与 Postman 完全一致，支持直接把返回案例写入本地 RAG 建索引。"""
    res = await pkulaw.post_mcp_raw(
        method=payload.method, params=payload.params,
        endpoint_url=payload.endpoint_url, override_token=payload.pkulaw_token, session_id=payload.session_id,
    )
    ingested_id: str | None = None
    if payload.ingest_to_rag and res.get("items"):
        if auth.role == "readonly":
            raise HTTPException(status_code=403, detail="只读角色不允许写入知识库")
        lines = [f"## [{it['rank']}] {it['title']}\n- 属性：{it.get('meta', '')}\n- 来源：{it.get('citation', '')}\n\n{it['content']}" for it in res["items"]]
        md_bytes = ("# 北大法宝 MCP 案例/法规抓取\n\n" + "\n\n---\n\n".join(lines) + "\n").encode("utf-8")
        file_hash = hashlib.sha256(md_bytes).hexdigest()
        existing = await repo.get_by_hash(file_hash)
        if existing:
            ingested_id = str(existing["id"])
        else:
            upload_dir = Path(settings.upload_dir)
            upload_dir.mkdir(parents=True, exist_ok=True)
            safe_name = f"{payload.doc_title[:28].strip() or 'pkulaw_cases'}.md"
            doc = await repo.create_document(safe_name, file_hash, len(md_bytes), auth.user_id)
            file_path = upload_dir / f"{doc['id']}_{safe_name}"
            file_path.write_bytes(md_bytes)
            ingested_id = str(doc["id"])
            background_tasks.add_task(ingest_service.process_file, doc["id"], file_path)
    return {**res, "ingested_doc_id": ingested_id}


@router.post("/mcp/fetch", response_model=McpFetchResponse)
async def mcp_fetch_data(
    payload: McpFetchRequest,
    background_tasks: BackgroundTasks,
    auth: AuthContext = Depends(get_current_auth),
    pkulaw: PkulawMcpClient = Depends(get_pkulaw_client),
    repo: RagRepo = Depends(get_rag_repo),
    ingest_service: IngestService = Depends(get_ingest_service),
) -> McpFetchResponse:
    """独立 MCP 数据获取接口：返回标准化文书/条目列表 + 原始 raw_payload 供结构分析，可选直接写入本地 RAG 建索引。"""
    res = await pkulaw.fetch_data(
        query=payload.query, top_k=payload.top_k,
        endpoint_url=payload.endpoint_url, tool_name=payload.tool_name, override_token=payload.pkulaw_token, filters=payload.filters,
    )
    ingested_id: UUID | None = None
    if payload.ingest_to_rag and res.get("items"):
        if auth.role == "readonly":
            raise HTTPException(status_code=403, detail="只读角色不允许写入知识库")
        lines = [f"## [{it['rank']}] {it['title']}\n- 属性：{it.get('meta', '')}\n- 来源：{it.get('citation', '')}\n\n{it['content']}" for it in res["items"]]
        md_bytes = ("# 北大法宝 MCP 抓取文书/内容\n\n" + "\n\n---\n\n".join(lines) + "\n").encode("utf-8")
        file_hash = hashlib.sha256(md_bytes).hexdigest()
        existing = await repo.get_by_hash(file_hash)
        if existing:
            ingested_id = existing["id"]
        else:
            upload_dir = Path(settings.upload_dir)
            upload_dir.mkdir(parents=True, exist_ok=True)
            safe_name = f"pkulaw_{payload.query[:24].strip() or 'query'}.md"
            doc = await repo.create_document(safe_name, file_hash, len(md_bytes), auth.user_id)
            file_path = upload_dir / f"{doc['id']}_{safe_name}"
            file_path.write_bytes(md_bytes)
            ingested_id = doc["id"]
            background_tasks.add_task(ingest_service.process_file, doc["id"], file_path)

    return McpFetchResponse(**{**res, "ingested_doc_id": ingested_id})


@router.get("/documents", response_model=list[DocumentOut] | PagedDocumentsOut)
async def list_documents(
    page: int | None = Query(default=None, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    keyword: str = Query(default=""),
    doc_type: str = Query(default="all"),
    _auth: AuthContext = Depends(get_current_auth),
    repo: RagRepo = Depends(get_rag_repo),
) -> list[DocumentOut] | PagedDocumentsOut:
    if page is None:
        return [DocumentOut(**r) for r in await repo.list_documents()]
    rows, total = await repo.list_documents_paged(page=page, page_size=page_size, keyword=keyword, doc_type=doc_type)
    return PagedDocumentsOut(items=[DocumentOut(**r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/documents/{doc_id}/chunks", response_model=list[ChunkItem])
async def list_document_chunks(
    doc_id: UUID, limit: int = Query(default=100, ge=1, le=500), offset: int = Query(default=0, ge=0),
    _auth: AuthContext = Depends(get_current_auth), repo: RagRepo = Depends(get_rag_repo),
) -> list[ChunkItem]:
    return [ChunkItem(**r) for r in await repo.list_chunks(doc_id, limit=limit, offset=offset)]


@router.post("/documents/upload", response_model=DocumentOut)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    auth: AuthContext = Depends(require_writable),
    repo: RagRepo = Depends(get_rag_repo),
    ingest_service: IngestService = Depends(get_ingest_service),
) -> DocumentOut:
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

    doc = existing if existing else await repo.create_document(safe_name, file_hash, total_size, auth.user_id)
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
    payload: AskRequest, _auth: AuthContext = Depends(get_current_auth), rag_service: RagService = Depends(get_rag_service),
) -> RetrieveResponse:
    return await rag_service.retrieve(payload)


@router.post("/ask", response_model=AskResponse)
async def ask_question(
    payload: AskRequest, _auth: AuthContext = Depends(get_current_auth), rag_service: RagService = Depends(get_rag_service),
) -> AskResponse:
    return await rag_service.ask(payload)


@router.post("/ask/stream")
async def ask_question_stream(
    payload: AskRequest, _auth: AuthContext = Depends(get_current_auth), rag_service: RagService = Depends(get_rag_service),
) -> StreamingResponse:
    return StreamingResponse(stream_ask(rag_service, payload), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
