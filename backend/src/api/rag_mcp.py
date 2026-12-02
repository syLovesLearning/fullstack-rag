"""014b：北大法宝 MCP 状态与抓取路由，HTTP 路径保持 /api/v1/rag/... 不变。"""

import hashlib
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from src.api.deps import get_current_auth, get_ingest_service, get_pkulaw_client, get_rag_repo
from src.config import settings
from src.infra.pkulaw_mcp import PkulawMcpClient
from src.repositories.rag_repo import RagRepo
from src.schemas.auth import AuthContext
from src.schemas.rag import McpFetchRequest, McpFetchResponse, McpRawPostRequest
from src.services.ingest_service import IngestService

router = APIRouter(prefix="/api/v1/rag", tags=["rag-mcp"])


@router.get("/pkulaw/status")
async def get_pkulaw_status(_auth: AuthContext = Depends(get_current_auth)) -> dict[str, str | bool]:
    tok = (settings.pkulaw_access_token or "").strip()
    return {"configured": bool(tok) and tok != "YOUR_ACCESS_TOKEN", "endpoint": settings.pkulaw_mcp_url}


@router.post("/mcp/post")
async def mcp_post_raw(
    payload: McpRawPostRequest, background_tasks: BackgroundTasks, auth: AuthContext = Depends(get_current_auth),
    pkulaw: PkulawMcpClient = Depends(get_pkulaw_client), repo: RagRepo = Depends(get_rag_repo),
    ingest_service: IngestService = Depends(get_ingest_service),
) -> dict:
    res = await pkulaw.post_mcp_raw(
        method=payload.method, params=payload.params, endpoint_url=payload.endpoint_url,
        override_token=payload.pkulaw_token, session_id=payload.session_id,
    )
    ingested_id: str | None = None
    if payload.ingest_to_rag and res.get("items"):
        if auth.role == "readonly":
            raise HTTPException(status_code=403, detail="只读角色不允许写入知识库")
        lines = [f"## [{it['rank']}] {it['title']}\n- 属性：{it.get('meta', '')}\n- 来源：{it.get('citation', '')}\n\n{it['content']}" for it in res["items"]]
        md_bytes = ("# 北大法宝 MCP 案例/法规抓取\n\n" + "\n\n---\n\n".join(lines) + "\n").encode("utf-8")
        existing = await repo.get_by_hash(hashlib.sha256(md_bytes).hexdigest())
        if existing:
            ingested_id = str(existing["id"])
        else:
            upload_dir = Path(settings.upload_dir)
            upload_dir.mkdir(parents=True, exist_ok=True)
            safe_name = f"{payload.doc_title[:28].strip() or 'pkulaw_cases'}.md"
            doc = await repo.create_document(safe_name, hashlib.sha256(md_bytes).hexdigest(), len(md_bytes), auth.user_id)
            file_path = upload_dir / f"{doc['id']}_{safe_name}"
            file_path.write_bytes(md_bytes)
            ingested_id = str(doc["id"])
            background_tasks.add_task(ingest_service.process_file, doc["id"], file_path)
    return {**res, "ingested_doc_id": ingested_id}


@router.post("/mcp/fetch", response_model=McpFetchResponse)
async def mcp_fetch_data(
    payload: McpFetchRequest, background_tasks: BackgroundTasks, auth: AuthContext = Depends(get_current_auth),
    pkulaw: PkulawMcpClient = Depends(get_pkulaw_client), repo: RagRepo = Depends(get_rag_repo),
    ingest_service: IngestService = Depends(get_ingest_service),
) -> McpFetchResponse:
    res = await pkulaw.fetch_data(
        query=payload.query, top_k=payload.top_k, endpoint_url=payload.endpoint_url, tool_name=payload.tool_name,
        override_token=payload.pkulaw_token, filters=payload.filters,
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
            (upload_dir / f"{doc['id']}_{safe_name}").write_bytes(md_bytes)
            ingested_id = doc["id"]
            background_tasks.add_task(ingest_service.process_file, doc["id"], upload_dir / f"{doc['id']}_{safe_name}")
    return McpFetchResponse(**{**res, "ingested_doc_id": ingested_id})
