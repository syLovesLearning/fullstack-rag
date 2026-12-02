"""012b 会话线程 REST 接口（/api/v1/rag/threads，按登录用户严格隔离）。"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from src.api.deps import get_chat_repo, get_current_auth
from src.repositories.chat_repo import ChatRepo
from src.schemas.auth import AuthContext
from src.schemas.chat import ChatMessageCreate, ChatMessageOut, ChatThreadCreate, ChatThreadOut

router = APIRouter(prefix="/api/v1/rag/threads", tags=["rag-threads"])


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话线程不存在或无权访问")


@router.get("", response_model=list[ChatThreadOut])
async def list_threads(
    auth: AuthContext = Depends(get_current_auth),
    repo: ChatRepo = Depends(get_chat_repo),
) -> list[ChatThreadOut]:
    return [ChatThreadOut(**thread) for thread in await repo.list_threads(auth.user_id)]


@router.post("", response_model=ChatThreadOut)
async def create_thread(
    payload: ChatThreadCreate | None = None,
    auth: AuthContext = Depends(get_current_auth),
    repo: ChatRepo = Depends(get_chat_repo),
) -> ChatThreadOut:
    title = payload.title if payload else "新会话"
    return ChatThreadOut(**await repo.create_thread(auth.user_id, title))


@router.get("/{thread_id}", response_model=ChatThreadOut)
async def get_thread(
    thread_id: UUID,
    auth: AuthContext = Depends(get_current_auth),
    repo: ChatRepo = Depends(get_chat_repo),
) -> ChatThreadOut:
    thread = await repo.get_thread(thread_id, auth.user_id)
    if not thread:
        raise _not_found()
    return ChatThreadOut(**thread)


@router.post("/{thread_id}/messages", response_model=ChatMessageOut)
async def add_message(
    thread_id: UUID,
    payload: ChatMessageCreate,
    auth: AuthContext = Depends(get_current_auth),
    repo: ChatRepo = Depends(get_chat_repo),
) -> ChatMessageOut:
    message = await repo.add_message(thread_id, auth.user_id, payload.model_dump())
    if not message:
        raise _not_found()
    return ChatMessageOut(**message)


@router.delete("/{thread_id}")
async def delete_thread(
    thread_id: UUID,
    auth: AuthContext = Depends(get_current_auth),
    repo: ChatRepo = Depends(get_chat_repo),
) -> dict[str, bool]:
    if not await repo.delete_thread(thread_id, auth.user_id):
        raise _not_found()
    return {"deleted": True}
