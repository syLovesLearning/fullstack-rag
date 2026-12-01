"""本地清洗目录批量入库脚本：把 clean/cases 或 clean/laws 下的 Markdown 批量向量化写入 PostgreSQL。"""

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from src.config import settings  # noqa: E402
from src.infra.embeddings import create_embedding_model  # noqa: E402
from src.infra.http_client import create_http_client  # noqa: E402
from src.infra.postgres import create_pg_pool  # noqa: E402
from src.repositories.rag_repo import RagRepo  # noqa: E402
from src.services.ingest_service import IngestService  # noqa: E402


def _parse_extract_meta(md_text: str) -> tuple[list[str], list[str], str, str, dict[str, Any]]:
    if not md_text.startswith("---\n"):
        return [], [], "unknown", "", {}
    end = md_text.find("\n---\n", 4)
    if end == -1:
        return [], [], "unknown", "", {}
    kv: dict[str, str] = {}
    for ln in md_text[4:end].splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            kv[k.strip()] = v.strip()

    def _json(key: str, default: Any) -> Any:
        try:
            return json.loads(kv.get(key, ""))
        except Exception:
            return default

    favor = kv.get("favor_party", "unknown").strip('"').strip("'") or "unknown"
    reason = kv.get("favor_reason", "").strip('"').strip("'")
    claims = _json("claims", [])
    outcomes = _json("outcomes", [])
    detail = _json("case_detail", {})
    return (
        claims if isinstance(claims, list) else [],
        outcomes if isinstance(outcomes, list) else [],
        favor,
        reason,
        detail if isinstance(detail, dict) else {},
    )


async def run_ingest(target_dir: Path, dry_run: bool) -> None:
    files = sorted(p for p in target_dir.rglob("*.md") if p.is_file())
    if not files:
        print(f"[warn] 未在 {target_dir} 找到 .md 文件")
        return
    if dry_run:
        print(f"[dry-run] 发现 {len(files)} 份 Markdown 文件")
        return

    pool = await create_pg_pool(settings.pg_dsn)
    http_client = create_http_client()
    repo = RagRepo(pool)
    embed = create_embedding_model(http_client)
    ingest = IngestService(repo, embed)

    created, skipped = 0, 0
    try:
        for idx, f in enumerate(files, start=1):
            raw_bytes = f.read_bytes()
            digest = hashlib.sha256(raw_bytes).hexdigest()
            claims, outcomes, favor, reason, detail = _parse_extract_meta(raw_bytes.decode("utf-8", errors="ignore"))
            existing = await repo.get_by_hash(digest)
            if existing and existing["status"] == "READY":
                await repo.update_case_extract(existing["id"], claims, outcomes, favor, reason, detail)
                skipped += 1
                continue
            doc = existing or await repo.create_document(f.name, digest, len(raw_bytes), None)
            await repo.update_case_extract(doc["id"], claims, outcomes, favor, reason, detail)
            await ingest.process_file(doc["id"], f, cleanup=False)
            created += 1
            print(f"[{idx}/{len(files)}] 已入库: {f.name} (favor={favor})", flush=True)
    finally:
        await http_client.aclose()
        await pool.close()

    print(f"DONE: 新增入库 {created} 份，已就绪同步元数据 {skipped} 份")


def main() -> None:
    ap = argparse.ArgumentParser(description="批量将本地清洗后 Markdown 灌入 PostgreSQL")
    ap.add_argument("--dir", required=True)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    asyncio.run(run_ingest(Path(args.dir).resolve(), args.dry_run))


if __name__ == "__main__":
    main()
