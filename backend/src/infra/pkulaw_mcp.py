"""北大法宝 Streamable HTTP MCP 客户端：完全对齐 Postman 直连格式，支持案例/法条一键检索与解析。"""

import json
from typing import Any

import httpx

from src.config import settings


def _parse_mcp_payload(resp: httpx.Response) -> dict[str, Any]:
    ctype = resp.headers.get("content-type", "").lower()
    if "text/event-stream" in ctype:
        last_obj: dict[str, Any] = {}
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                raw = line[5:].strip()
                if raw and raw != "[DONE]":
                    try:
                        last_obj = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
        return last_obj
    raw_text = resp.text.strip()
    return json.loads(raw_text) if raw_text else {}


def _build_item_content(rec: dict[str, Any]) -> str:
    """把一条记录整理成适合 RAG 切片的可读正文（法条取原文，案例用结构化字段拼装）。"""
    if rec.get("article_content"):
        return str(rec["article_content"])
    for key in ("fulltext", "content", "gist"):
        if rec.get(key):
            return str(rec[key])

    parts: list[str] = []
    reasoning = rec.get("identified") or rec.get("controversial_focus")
    if reasoning:
        parts.append("本院认为：" + str(reasoning).strip())
    for key, label in (
        ("judgment_result", "裁判结果"),
        ("referee_basis", "法律依据"),
        ("fulltext_snippet", "案情摘要"),
        ("trial_after", "审理经过"),
    ):
        val = rec.get(key)
        if isinstance(val, list):
            val = "\n".join(str(x) for x in val)
        val = (val or "").strip()
        if val:
            parts.append(f"{label}：{val}")
    if parts:
        return "\n".join(parts)
    minimal = " ".join(str(rec[k]) for k in ("title", "case_number", "court", "party") if rec.get(k)).strip()
    return minimal or json.dumps(rec, ensure_ascii=False)


def parse_mcp_items(result_obj: dict[str, Any], limit: int = 20) -> list[dict[str, Any]]:
    records: list[Any] = []
    structured = result_obj.get("structuredContent")
    if isinstance(structured, dict):
        for k in ("result", "list", "data", "items"):
            if isinstance(structured.get(k), list):
                records.extend(structured[k])
                break
    for block in result_obj.get("content", []):
        raw_text = block.get("text", "") if isinstance(block, dict) else str(block)
        if not raw_text.strip():
            continue
        try:
            parsed = json.loads(raw_text)
            if isinstance(parsed, list):
                records.extend(parsed)
            elif isinstance(parsed, dict):
                arr = parsed.get("result") or parsed.get("data") or parsed.get("list") or parsed.get("items")
                records.extend(arr if isinstance(arr, list) else [parsed])
        except json.JSONDecodeError:
            records.append(raw_text.strip())
    items: list[dict[str, Any]] = []
    for idx, rec in enumerate(records[:limit], start=1):
        if isinstance(rec, dict):
            title = str(rec.get("title") or rec.get("law_title") or rec.get("caseName") or f"法宝检索结果 #{idx}")
            sub = str(rec.get("article_label") or rec.get("case_number") or "")
            content = _build_item_content(rec)
            meta = " · ".join(str(v) for k in ("case_number", "doc_no", "court", "party", "last_instance_date", "timeliness", "effectiveness", "issue_department") if (v := rec.get(k)))
            items.append({"rank": idx, "title": f"{title} {sub}".strip(), "meta": meta, "content": content, "citation": str(rec.get("citation") or rec.get("url") or ""), "raw": rec})
        else:
            items.append({"rank": idx, "title": f"北大法宝返回 #{idx}", "meta": "", "content": str(rec), "citation": "", "raw": rec})
    return items


class PkulawMcpClient:
    def __init__(self, http_client: httpx.AsyncClient) -> None:
        self._http = http_client

    def is_configured(self, override_token: str | None = None) -> bool:
        token = (override_token or settings.pkulaw_access_token or "").strip()
        return bool(token) and token != "YOUR_ACCESS_TOKEN"

    def _headers(self, token: str, session_id: str | None = None) -> dict[str, str]:
        token = (token or "").strip()
        if token.lower().startswith("bearer "):
            token = token[7:].strip()
        h = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if session_id:
            h["Mcp-Session-Id"] = session_id
        return h

    async def _rpc(
        self, url: str, token: str, method: str, params: dict[str, Any] | None = None,
        rpc_id: int | None = 2, session_id: str | None = None,
    ) -> tuple[dict[str, Any], str | None]:
        body: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if rpc_id is not None:
            body["id"] = rpc_id
        if params is not None:
            body["params"] = params
        resp = await self._http.post(url, headers=self._headers(token, session_id), json=body, timeout=45.0)
        resp.raise_for_status()
        next_sid = resp.headers.get("mcp-session-id") or session_id
        return ({}, next_sid) if rpc_id is None else (_parse_mcp_payload(resp), next_sid)

    async def post_mcp_raw(
        self, method: str, params: dict[str, Any] | None = None,
        endpoint_url: str | None = None, override_token: str | None = None, session_id: str | None = None,
    ) -> dict[str, Any]:
        """完全复刻 Postman 行为：直接 POST jsonrpc 2.0 报文，同时解析 items 供前端展示与入库。"""
        token = (override_token or settings.pkulaw_access_token or "").strip()
        url = (endpoint_url or settings.pkulaw_mcp_url or "").strip()
        if not self.is_configured(token):
            return {"ok": False, "endpoint": url, "method": method, "session_id": session_id, "items": [], "error": "未配置 PKULAW_ACCESS_TOKEN", "data": None}
        try:
            data, sid = await self._rpc(url, token, method, params or {}, rpc_id=2, session_id=session_id)
            result_obj = data.get("result", {}) if isinstance(data, dict) else {}
            is_err = bool(result_obj.get("isError")) or ("error" in data if isinstance(data, dict) else False)
            items = [] if is_err else parse_mcp_items(result_obj, limit=50)
            err_msg = ""
            if isinstance(data, dict) and "error" in data:
                err_msg = str(data["error"])
            elif result_obj.get("isError"):
                texts = [b.get("text", "") for b in result_obj.get("content", []) if isinstance(b, dict) and b.get("text")]
                err_msg = " | ".join(texts) or "MCP 返回 isError=true"
            return {"ok": not is_err, "endpoint": url, "method": method, "session_id": sid, "items": items, "error": err_msg, "data": data}
        except Exception as exc:
            return {"ok": False, "endpoint": url, "method": method, "session_id": session_id, "items": [], "error": f"{type(exc).__name__}: {exc}", "data": None}

    async def fetch_data(
        self, query: str, top_k: int = 5, endpoint_url: str | None = None,
        tool_name: str | None = None, override_token: str | None = None, filters: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = (endpoint_url or settings.pkulaw_mcp_url or "").strip()
        is_case = "mcp-case" in url or (tool_name or "").startswith("search_cases")
        actual_tool = tool_name or ("search_cases_by_keyword" if is_case else "search_law_articles")
        if is_case:
            args: dict[str, Any] = {
                "fulltext": query,
                "fulltext_match": "fuzzy",
                "page_size": max(1, min(50, top_k)),
                "sort": "relevance",
            }
            if filters:
                for k in ("title", "category", "court", "start_last_instance_date", "end_last_instance_date", "fulltext_match", "sort"):
                    if filters.get(k):
                        args[k] = filters[k]
        else:
            args = {"query_text": query, "size": max(5, min(20, top_k))}
            if filters:
                for k in ("library", "timeliness", "issue_department", "implement_date_start", "implement_date_end"):
                    if filters.get(k):
                        args[k] = filters[k]

        raw_res = await self.post_mcp_raw("tools/call", {"name": actual_tool, "arguments": args}, endpoint_url=url, override_token=override_token)
        return {
            "enabled": True,
            "endpoint": url,
            "tool_name": actual_tool,
            "available_tools": [actual_tool],
            "arguments_used": args,
            "items": raw_res.get("items", [])[:top_k],
            "raw_payload": raw_res.get("data"),
            "error": raw_res.get("error", ""),
        }

    async def search_laws(self, query: str, top_k: int = 5, override_token: str | None = None) -> dict[str, Any]:
        return await self.fetch_data(
            query=query, top_k=top_k, endpoint_url="https://apim-gateway.pkulaw.com/mcp-law-search-service",
            tool_name="search_law_articles", override_token=override_token,
        )
