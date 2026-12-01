"""测试集自动生成（支持本地规则提取与 LLM 生成）及批量召回评测服务。"""

import json
import re
from uuid import UUID

import httpx

from src.config import settings
from src.infra.law_linker import extract_substantive_articles
from src.repositories.eval_repo import EvalRepo
from src.repositories.rag_repo import RagRepo
from src.schemas.rag import AskRequest, EvalCaseOut, SourceChunk
from src.services.rag_service import RagService

_KEY_RE = re.compile(r"第\d+条|[A-Za-z0-9_-]{3,}|[\u4e00-\u9fff]{3,8}")
_CITE_RE = re.compile(r"\[(\d{1,3})\]")


class EvalService:
    def __init__(
        self, eval_repo: EvalRepo, rag_repo: RagRepo, rag_service: RagService, http_client: httpx.AsyncClient
    ) -> None:
        self._eval_repo = eval_repo
        self._rag_repo = rag_repo
        self._rag = rag_service
        self._http = http_client

    def _rule_generate_from_chunk(self, chunk: dict) -> tuple[str, str, str]:
        content: str = chunk["content"].strip()
        lines = [ln.strip(" #-*0123456789.") for ln in content.splitlines() if len(ln.strip()) >= 6]
        topic = lines[0][:36] if lines else content[:36]
        keys = [k for k in _KEY_RE.findall(content) if len(k) >= 2]
        keyword = keys[0] if keys else topic[:8]
        question = f"关于“{topic}”，文档中的具体规定或说明是什么？"
        return question, keyword, content[:220]

    async def _llm_generate_from_chunk(self, content: str) -> tuple[str, str, str] | None:
        url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
        prompt = (
            "基于以下文档片段，生成 1 道用于检验 RAG 检索命中率的测试题，严格返回 JSON："
            '{"question":"用户自然语言提问","keyword":"答案中必须包含的核心词或条款号","answer":"标准参考答案"}\n\n'
            f"片段内容：\n{content[:800]}"
        )
        try:
            resp = await self._http.post(
                url,
                headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                json={"model": settings.llm_model, "temperature": 0.3, "messages": [{"role": "user", "content": prompt}]},
                timeout=45.0,
            )
            resp.raise_for_status()
            raw = resp.json()["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", raw, re.S)
            if not m:
                return None
            obj = json.loads(m.group(0))
            return str(obj["question"]), str(obj.get("keyword", "")), str(obj.get("answer", ""))
        except Exception:
            return None

    async def generate_cases(self, doc_id: UUID | None, count: int) -> list[EvalCaseOut]:
        chunks = await self._rag_repo.sample_chunks(doc_id, count)
        if not chunks:
            return []

        use_llm = (
            settings.llm_mode.lower() == "llm"
            and settings.llm_api_key
            and settings.llm_api_key != "your_api_key"
        )
        created: list[EvalCaseOut] = []
        for ch in chunks:
            pair = await self._llm_generate_from_chunk(ch["content"]) if use_llm else None
            cat = "llm_gen" if pair else "auto_gen"
            if pair is None:
                pair = self._rule_generate_from_chunk(ch)
            q, kw, ans = pair
            row = await self._eval_repo.create_case(
                question=q,
                expected_keyword=kw,
                expected_answer=ans,
                source_doc_id=ch["doc_id"],
                source_chunk_idx=ch["chunk_index"],
                category=cat,
            )
            created.append(EvalCaseOut(**row))
        return created

    async def run_all(self, search_mode: str = "hybrid", top_k: int = 5, with_faithfulness: bool = False) -> dict:
        cases = await self._eval_repo.list_cases()
        hit_count = 0
        faithful_count = 0
        updated: list[EvalCaseOut] = []

        for c in cases:
            req = AskRequest(
                question=c["question"], top_k=top_k, search_mode=search_mode,
                history=c.get("context_history") or [],
            )
            res = await (self._rag.ask(req) if with_faithfulness else self._rag.retrieve(req))
            kw = (c.get("expected_keyword") or "").strip().lower()
            hit_rank: int | None = None
            hit_score: float | None = None

            for idx, src in enumerate(res.sources, start=1):
                matched_kw = bool(kw) and (kw in src.content.lower())
                matched_chunk = (
                    c.get("source_doc_id") is not None
                    and str(src.doc_id) == str(c["source_doc_id"])
                    and src.chunk_index == c.get("source_chunk_idx")
                )
                if matched_kw or matched_chunk:
                    hit_rank = idx
                    hit_score = src.score
                    break

            is_hit = hit_rank is not None
            if is_hit:
                hit_count += 1
            f_ok: bool | None = None
            f_detail: dict | None = None
            if with_faithfulness:
                f_detail = self.check_faithfulness(getattr(res, "answer", ""), res.sources)
                f_ok = bool(f_detail["faithfulness_ok"])
                if f_ok:
                    faithful_count += 1
            await self._eval_repo.update_eval_result(c["id"], is_hit, hit_rank, hit_score, f_ok, f_detail)
            updated.append(EvalCaseOut(**{
                **c, "last_hit": is_hit, "last_rank": hit_rank, "last_score": hit_score,
                "last_faithful": f_ok if with_faithfulness else c.get("last_faithful"),
                "last_faithfulness_detail": f_detail if f_detail is not None else (c.get("last_faithfulness_detail") or {}),
            }))

        total = len(updated)
        hit_rate = round(hit_count / total, 4) if total else 0.0
        out: dict = {"total": total, "hits": hit_count, "hit_rate": hit_rate, "search_mode": search_mode, "cases": updated}
        if with_faithfulness:
            out["faithful_count"] = faithful_count
            out["faithfulness_rate"] = round(faithful_count / total, 4) if total else 0.0
        return out

    @staticmethod
    def check_faithfulness(answer: str, sources: list[SourceChunk]) -> dict:
        """008：校验回答中的 [n] 引用角标是否越界、实体法条是否均存在于命中片段。"""
        max_idx = len(sources)
        oob_citations = sorted({int(m) for m in _CITE_RE.findall(answer or "") if int(m) < 1 or int(m) > max_idx})
        src_texts: list[str] = []
        for s in sources:
            body = s.context_text or s.content
            src_texts.append(body)
            stem = re.sub(r"^(?:L\d+_)|(\.\w+)$", "", s.file_name)
            for art in re.findall(r"第[零一二三四五六七八九十百\d]+条", body):
                src_texts.append(f"《{stem}》{art}")
        src_articles = {(law, num) for law, _, num in extract_substantive_articles(src_texts, limit=80)}
        hallucinated = [
            f"《{law}》{cn}"
            for law, cn, num in extract_substantive_articles([answer or ""], limit=20)
            if (law, num) not in src_articles
        ]
        return {
            "faithfulness_ok": not oob_citations and not hallucinated,
            "oob_citations": oob_citations,
            "hallucinated_articles": hallucinated,
        }
