"""FastAPI 依赖注入装配与 JWT 鉴权。"""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from src.config import settings
from src.infra.embeddings import create_embedding_model
from src.infra.pkulaw_mcp import PkulawMcpClient
from src.repositories.chat_repo import ChatRepo
from src.repositories.eval_repo import EvalRepo
from src.repositories.rag_repo import RagRepo
from src.repositories.user_repo import UserRepo
from src.schemas.auth import AuthContext
from src.services.eval_service import EvalService
from src.services.ingest_service import IngestService
from src.services.rag_service import RagService

_bearer = HTTPBearer(auto_error=False)


def create_access_token(auth: AuthContext) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {
        "sub": str(auth.user_id),
        "username": auth.username,
        "role": auth.role,
        "groups": auth.groups,
        "exp": expire,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def get_user_repo(request: Request) -> UserRepo:
    return UserRepo(request.app.state.pg_pool)


def get_rag_repo(request: Request) -> RagRepo:
    return RagRepo(request.app.state.pg_pool)


def get_eval_repo(request: Request) -> EvalRepo:
    return EvalRepo(request.app.state.pg_pool)


def get_chat_repo(request: Request) -> ChatRepo:
    return ChatRepo(request.app.state.pg_pool)


def get_pkulaw_client(request: Request) -> PkulawMcpClient:
    return PkulawMcpClient(request.app.state.http_client)


def get_ingest_service(request: Request, repo: RagRepo = Depends(get_rag_repo)) -> IngestService:
    return IngestService(repo, create_embedding_model(request.app.state.http_client))


def get_rag_service(request: Request, repo: RagRepo = Depends(get_rag_repo)) -> RagService:
    return RagService(repo, create_embedding_model(request.app.state.http_client), request.app.state.http_client)


def get_eval_service(
    request: Request,
    eval_repo: EvalRepo = Depends(get_eval_repo),
    rag_repo: RagRepo = Depends(get_rag_repo),
    rag_service: RagService = Depends(get_rag_service),
) -> EvalService:
    return EvalService(eval_repo, rag_repo, rag_service, request.app.state.http_client)


async def get_current_auth(cred: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> AuthContext:
    if cred is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing Bearer token")
    try:
        payload = jwt.decode(cred.credentials, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return AuthContext(
            user_id=UUID(payload["sub"]),
            username=payload["username"],
            role=payload.get("role", "user"),
            groups=payload.get("groups", ["public"]),
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token") from exc


def require_writable(auth: AuthContext = Depends(get_current_auth)) -> AuthContext:
    if auth.role == "readonly":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="只读角色不允许修改数据")
    return auth
