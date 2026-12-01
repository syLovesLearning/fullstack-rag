"""LlamaIndex 向量模型抽象层：默认确定性本地哈希向量（零依赖可测命中），预留本地/云端切换口子。"""

import asyncio
import hashlib
import math
import re

import httpx
from llama_index.core.embeddings import BaseEmbedding
from pydantic import PrivateAttr

from src.config import settings

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]+|[\u4e00-\u9fff]")


def _hash_text_to_vec(text: str, dim: int) -> list[float]:
    """确定性字符 2-gram + 词袋哈希向量（L2 归一化），保证关键词重叠时余弦相似度真实命中。"""
    vec = [0.0] * dim
    tokens = _TOKEN_RE.findall(text.lower())
    if not tokens:
        vec[0] = 1.0
        return vec

    features = list(tokens)
    for i in range(len(tokens) - 1):
        features.append(tokens[i] + tokens[i + 1])

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "little")
        idx = val % dim
        sign = 1.0 if (val & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class LocalHashEmbedding(BaseEmbedding):
    """零外部依赖的确定性 Mock 向量器，用于全链路入库与召回命中验证。"""

    dim: int = 1024

    def _get_query_embedding(self, query: str) -> list[float]:
        return _hash_text_to_vec(query, self.dim)

    def _get_text_embedding(self, text: str) -> list[float]:
        return _hash_text_to_vec(text, self.dim)

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return _hash_text_to_vec(query, self.dim)

    async def _aget_text_embedding(self, text: str) -> list[float]:
        return _hash_text_to_vec(text, self.dim)


class OpenAICompatEmbedding(BaseEmbedding):
    """OpenAI 兼容接口向量器（支持智谱 embedding-3、本地 Ollama /v1 等）。"""

    base_url: str
    api_key: str
    model: str
    dim: int = 1024
    _http: httpx.AsyncClient = PrivateAttr()

    def __init__(self, http_client: httpx.AsyncClient, **data) -> None:
        super().__init__(**data)
        self._http = http_client

    async def _embed_many(self, texts: list[str]) -> list[list[float]]:
        url = f"{self.base_url.rstrip('/')}/embeddings"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {"model": self.model, "input": texts, "dimensions": self.dim}
        for attempt in range(4):
            resp = await self._http.post(url, headers=headers, json=payload, timeout=90.0)
            if resp.status_code in (429, 502, 503, 504) and attempt < 3:
                await asyncio.sleep(2**attempt)
                continue
            resp.raise_for_status()
            data = resp.json()["data"]
            vecs = []
            for item in sorted(data, key=lambda x: x["index"]):
                v = item["embedding"]
                if len(v) > self.dim:
                    v = v[: self.dim]
                    norm = math.sqrt(sum(x * x for x in v)) or 1.0
                    v = [x / norm for x in v]
                vecs.append(v)
            return vecs
        raise RuntimeError("Embedding 接口重试多次后仍然失败")

    def _get_query_embedding(self, query: str) -> list[float]:
        raise NotImplementedError("请使用异步接口 aget_query_embedding")

    def _get_text_embedding(self, text: str) -> list[float]:
        raise NotImplementedError("请使用异步接口 aget_text_embedding")

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return (await self._embed_many([query]))[0]

    async def _aget_text_embedding(self, text: str) -> list[float]:
        return (await self._embed_many([text]))[0]

    async def aget_text_embedding_batch(self, texts: list[str], show_progress: bool = False, **kwargs) -> list[list[float]]:
        return await self._embed_many(texts)


def create_embedding_model(http_client: httpx.AsyncClient) -> BaseEmbedding:
    """向量模型工厂：后续接入本地 Ollama / FastEmbed 只需在此新增分支。"""
    provider = settings.embedding_provider.lower().strip()
    if provider == "mock":
        return LocalHashEmbedding(dim=settings.embedding_dim, embed_batch_size=settings.embed_batch_size)
    if provider == "openai":
        if not settings.llm_api_key or settings.llm_api_key == "your_api_key":
            raise RuntimeError("EMBEDDING_PROVIDER=openai 时请在 backend/.env 配置 LLM_API_KEY")
        return OpenAICompatEmbedding(
            http_client=http_client,
            base_url=settings.embedding_base_url or settings.llm_base_url,
            api_key=settings.llm_api_key,
            model=settings.embedding_model,
            dim=settings.embedding_dim,
            embed_batch_size=settings.embed_batch_size,
        )
    raise ValueError(f"不支持的 EMBEDDING_PROVIDER: {provider}")
