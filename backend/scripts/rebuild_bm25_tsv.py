"""003 跨平台中文 BM25 回填脚本（幂等，可重复执行）。

存量 rag_chunks.tsv 是按旧版明文中文词元构建的，在 macOS PG17 等 libc locale 下会 0 命中。
本脚本用 `encode_bm25_tokens`（中文词元→纯 ASCII）按 id 分批重建全部 tsv，
与新写入路径（rag_repo.insert_chunks_batch）和查询路径（search_bm25/search_law_chunks）同源。

用法：python scripts/rebuild_bm25_tsv.py
"""

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import psycopg  # noqa: E402

from src.config import settings  # noqa: E402
from src.infra.tokenizer import encode_bm25_tokens  # noqa: E402

BATCH = 500


def rebuild(dsn: str) -> int:
    total = 0
    last_id = None
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM rag_chunks;")
            print(f"[rebuild] rag_chunks 总行数: {cur.fetchone()[0]}")
        while True:
            with conn.cursor() as cur:
                if last_id is None:
                    cur.execute("SELECT id, content FROM rag_chunks ORDER BY id LIMIT %s;", (BATCH,))
                else:
                    cur.execute(
                        "SELECT id, content FROM rag_chunks WHERE id > %s ORDER BY id LIMIT %s;",
                        (last_id, BATCH),
                    )
                rows = cur.fetchall()
                if not rows:
                    break
                cur.executemany(
                    "UPDATE rag_chunks SET tsv = to_tsvector('simple', %s) WHERE id = %s;",
                    [(encode_bm25_tokens(content or ""), cid) for cid, content in rows],
                )
            conn.commit()
            last_id = rows[-1][0]
            total += len(rows)
            print(f"[rebuild] 已回填 {total} 行 ...")
    return total


def main() -> None:
    if not settings.pg_dsn:
        raise SystemExit("[rebuild] 未配置 PG_DSN，终止。")
    n = rebuild(settings.pg_dsn)
    print(f"[done] tsv 重建完成，共更新 {n} 行（幂等，可重复执行）。")


if __name__ == "__main__":
    main()
