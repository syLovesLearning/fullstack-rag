"""全局配置：优先向上查找 .env；找不到时回落到 backend/.env。"""

from pathlib import Path

from dotenv import find_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

_FALLBACK_ENV = Path(__file__).resolve().parent.parent / ".env"


def _locate_env() -> str:
    found = find_dotenv(usecwd=True)
    return found if found else str(_FALLBACK_ENV)


class Settings(BaseSettings):
    env: str = "dev"
    pg_dsn: str = ""
    jwt_secret: str = "dev-secret-change-in-production"
    resume_access_key: str = "18968112970"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440
    cors_origins: str = "http://localhost:5177,http://127.0.0.1:5177,http://localhost:5173,http://127.0.0.1:5173"

    embedding_provider: str = "mock"  # mock | openai
    llm_mode: str = "retrieve_only"  # retrieve_only | llm

    llm_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    embedding_base_url: str = ""  # 向量接口地址，为空时回落到 llm_base_url
    llm_api_key: str = "your_api_key"
    llm_model: str = "glm-4-flash"
    embedding_model: str = "embedding-3"
    embedding_dim: int = 1024

    # 003 可选 Rerank 精排：兼容 HTTP POST {base_url}/rerank；留空则启用本地词面+法条锚点降级重排
    rerank_base_url: str = ""
    rerank_model: str = "bge-reranker-v2-m3"

    pkulaw_mcp_url: str = "https://apim-gateway.pkulaw.com/mcp-law-search-service"
    pkulaw_access_token: str = ""

    upload_dir: str = "./uploads"
    chunk_size: int = 512
    chunk_overlap: int = 64
    embed_batch_size: int = 32

    model_config = SettingsConfigDict(
        env_file=_locate_env(),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
