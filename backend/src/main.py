"""FastAPI 应用入口：托管 PostgreSQL 连接池、HTTPX 客户端与全局异常日志。"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api import auth, cases, chat, eval as eval_api, rag, rag_mcp
from src.config import settings
from src.infra.http_client import close_http_client, create_http_client
from src.infra.postgres import close_pg_pool, create_pg_pool

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("fullstack_rag")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    if settings.env != "dev" and settings.jwt_secret == "dev-secret-change-in-production":
        raise RuntimeError("生产环境必须配置专用 JWT_SECRET，拒绝启动")
    if not settings.pg_dsn:
        raise RuntimeError("缺少 PG_DSN 配置，请检查 backend/.env")
    app.state.pg_pool = await create_pg_pool(settings.pg_dsn)
    app.state.http_client = create_http_client()
    try:
        yield
    finally:
        await close_http_client(app.state.http_client)
        await close_pg_pool(app.state.pg_pool)


app = FastAPI(title="Fullstack RAG API", version="1.2.0", lifespan=lifespan)

origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def catch_exceptions_middleware(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception as exc:
        logger.exception("Unhandled 500 on %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}"})


app.include_router(auth.router)
app.include_router(rag.router)
app.include_router(rag_mcp.router)
app.include_router(cases.router)
app.include_router(eval_api.router)
app.include_router(chat.router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
