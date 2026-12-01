"""使用对话大模型（默认 glm-5.3-flash）抽取诉求-事实-法条-判定链、发起者、违法行为及诉讼成本，回写 Frontmatter。"""

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

import httpx

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.config import settings  # noqa: E402

_SYSTEM_PROMPT = (
    "你是中国劳动法裁判文书结构化抽取助手。请严格依据原文返回合法 JSON（不要 Markdown 代码块，严禁编造原文未提及的数字或法条）：\n"
    '{"initiator":"employee|employer|both|unknown",'
    '"claim_items":[{"claim":"具体诉求(含金额)","key_fact":"法院认定与该项最相关的客观事实(30字内)","citation":"适用法条(未提则空串)","verdict":"supported|partial|rejected|withdrawn","outcome":"该项最终判项与金额"}],'
    '"favor_party":"employee|employer|partial|unknown","favor_reason":"25字内说明胜败倾向依据",'
    '"illegal_party":"employer|employee|none","illegal_acts":["仅当法院明确认定构成违法/侵权时列具体行为，否则空数组"],'
    '"duration_months":null,"duration_note":"如2024-04仲裁至2024-11一审(未提则空串)",'
    '"hearing_count":null,"court_fee":"如案件受理费10元由公司负担(未提则空串)"}'
)


def _split_fm(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    meta: dict[str, str] = {}
    for ln in text[4:end].splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta, text[end + 5 :].strip()


def _build_snippet(body: str) -> str:
    secs: dict[str, str] = {}
    for ch in re.split(r"(?m)^##\s+", body):
        head, _, txt = ch.partition("\n")
        secs[head.strip()] = txt.strip()
    return "\n\n".join([
        f"【审理经过】\n{secs.get('审理经过', '')[:700]}",
        f"【案情摘要】\n{secs.get('案情摘要', '')[:1200]}",
        f"【本院认为】\n{secs.get('本院认为', '')[-1400:]}",
        f"【裁判结果】\n{secs.get('裁判结果', '')[:1000]}",
        f"【法律依据】\n{secs.get('法律依据', '')[:400]}",
    ])


def _normalize_result(obj: dict) -> tuple[list[str], list[str], str, str, dict]:
    claim_items = []
    for it in (obj.get("claim_items") or [])[:8]:
        if isinstance(it, dict) and str(it.get("claim", "")).strip():
            verdict = str(it.get("verdict", "unknown")).strip()
            if verdict not in ("supported", "partial", "rejected", "withdrawn"):
                verdict = "unknown"
            claim_items.append({
                "claim": str(it.get("claim", "")).strip()[:120],
                "key_fact": str(it.get("key_fact", "")).strip()[:120],
                "citation": str(it.get("citation", "")).strip()[:80],
                "verdict": verdict,
                "outcome": str(it.get("outcome", "")).strip()[:120],
            })
    claims = [x["claim"] for x in claim_items]
    outcomes = [x["outcome"] for x in claim_items if x["outcome"]]
    favor = str(obj.get("favor_party", "unknown")).strip()
    if favor not in ("employee", "employer", "partial", "unknown"):
        favor = "unknown"
    reason = str(obj.get("favor_reason", "")).strip()[:200]
    initiator = str(obj.get("initiator", "unknown")).strip()
    if initiator not in ("employee", "employer", "both", "unknown"):
        initiator = "unknown"
    illegal_party = str(obj.get("illegal_party", "none")).strip()
    if illegal_party not in ("employer", "employee", "none"):
        illegal_party = "none"
    illegal_acts = [str(x).strip()[:100] for x in (obj.get("illegal_acts") or []) if str(x).strip()][:5]
    detail = {
        "initiator": initiator,
        "claim_items": claim_items,
        "illegal_party": illegal_party,
        "illegal_acts": illegal_acts,
        "duration_months": obj.get("duration_months") if isinstance(obj.get("duration_months"), (int, float)) else None,
        "duration_note": str(obj.get("duration_note", "")).strip()[:80],
        "hearing_count": obj.get("hearing_count") if isinstance(obj.get("hearing_count"), int) else None,
        "court_fee": str(obj.get("court_fee", "")).strip()[:80],
    }
    return claims, outcomes, favor, reason, detail


async def _extract_one(client: httpx.AsyncClient, model: str, path: Path, force: bool, sem: asyncio.Semaphore) -> str:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    meta, body = _split_fm(raw)
    if not force and '"initiator"' in meta.get("case_detail", "") and meta.get("favor_party", "").strip('"') in ("employee", "employer", "partial"):
        return "skip"

    url = f"{settings.llm_base_url.rstrip('/')}/chat/completions"
    snippet = _build_snippet(body)
    async with sem:
        for attempt in range(3):
            try:
                resp = await client.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                    json={"model": model, "temperature": 0.1, "messages": [{"role": "system", "content": _SYSTEM_PROMPT}, {"role": "user", "content": f"文件名：{path.name}\n\n{snippet}"}]},
                    timeout=75.0,
                )
                if resp.status_code in (429, 503):
                    await asyncio.sleep(2**attempt)
                    continue
                resp.raise_for_status()
                m = re.search(r"\{.*\}", resp.json()["choices"][0]["message"]["content"], re.S)
                if not m:
                    print(f"[warn] bad_json: {path.name}", flush=True)
                    return f"bad_json:{path.name}"
                claims, outcomes, favor, reason, detail = _normalize_result(json.loads(m.group(0)))
                meta["claims"] = json.dumps(claims, ensure_ascii=False)
                meta["outcomes"] = json.dumps(outcomes, ensure_ascii=False)
                meta["favor_party"] = json.dumps(favor, ensure_ascii=False)
                meta["favor_reason"] = json.dumps(reason, ensure_ascii=False)
                meta["case_detail"] = json.dumps(detail, ensure_ascii=False)
                path.write_text("---\n" + "\n".join(f"{k}: {v}" for k, v in meta.items()) + "\n---\n\n" + body + "\n", encoding="utf-8")
                print(f"[ok] {path.name} -> {favor} | 发起:{detail['initiator']} ({len(detail['claim_items'])}项)", flush=True)
                return f"ok:{favor}"
            except Exception as exc:
                if attempt == 2:
                    print(f"[err] {path.name}: {exc}", flush=True)
                    return f"err:{path.name}:{exc}"
                await asyncio.sleep(1 + attempt)
    return f"err:{path.name}"


async def main_async(target_dir: Path, model: str, concurrency: int, force: bool) -> None:
    if not settings.llm_api_key or settings.llm_api_key == "your_api_key":
        raise SystemExit("请先在 backend/.env 配置有效的 LLM_API_KEY")
    files = sorted(p for p in target_dir.glob("*.md") if p.is_file())
    if not files:
        raise SystemExit(f"未在 {target_dir} 找到 .md 文件")
    sem = asyncio.Semaphore(max(1, concurrency))
    async with httpx.AsyncClient() as client:
        results = await asyncio.gather(*[_extract_one(client, model, p, force, sem) for p in files])
    ok = sum(1 for r in results if r.startswith("ok:"))
    skip = sum(1 for r in results if r == "skip")
    print(f"抽取完成 ({model}): 总计 {len(files)} | 新增 {ok} | 跳过 {skip} | 失败 {len(files) - ok - skip}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="批量用 LLM 抽取诉求-事实-法条-判定链与发起者")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--model", default="glm-5.3-flash")
    ap.add_argument("--concurrency", type=int, default=8)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    asyncio.run(main_async(Path(args.dir).resolve(), args.model, args.concurrency, args.force))


if __name__ == "__main__":
    main()
