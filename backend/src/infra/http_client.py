"""全局异步 HTTPX 客户端生命周期管理（供 LLM / 视觉模型长耗时调用复用连接池）。"""

import httpx


def create_http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=15.0))


async def close_http_client(client: httpx.AsyncClient | None) -> None:
    if client is not None:
        await client.aclose()
