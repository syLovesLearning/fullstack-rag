"""fix-003 法条正文精确匹配与 UI 宽度 — 不可篡改考卷（TC-01 ~ TC-02）。

- TC-01 复用 conftest.py 的 `test_pg_dsn` fixture（隔离测试库）：精确条号优先 + 隔离《…实施条例》
- TC-02 仅做静态行数扫描（全量回归由链路结尾 `python scripts/verify.py` 验证）
"""

from pathlib import Path

import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.repositories.rag_repo import RagRepo

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_SRC = ROOT / "frontend" / "src"
BACKEND_SRC = ROOT / "backend" / "src"
VIEW = FRONTEND_SRC / "views" / "RagWorkspaceView.vue"
REPO = BACKEND_SRC / "repositories" / "rag_search_repo.py"


def _vec(idx: int, dim: int = 1024) -> list[float]:
    v = [0.0] * dim
    v[idx] = 1.0
    return v


@pytest.mark.asyncio
async def test_tc01_exact_article_and_regulation_isolation(test_pg_dsn):
    pool = AsyncConnectionPool(
        conninfo=test_pg_dsn, min_size=1, max_size=4, open=False, kwargs={"row_factory": dict_row}
    )
    await pool.open()
    try:
        async with pool.connection() as conn, conn.cursor() as cur:
            for table in ("rag_eval_cases", "rag_chunks", "rag_documents", "users"):
                await cur.execute(f"TRUNCATE {table} CASCADE")

        repo = RagRepo(pool)
        law = await repo.create_document("L01_劳动合同法.md", "fix003-law", 10, None)
        await repo.insert_chunks_batch(law["id"], [
            (0, "第十四条 …… 无固定期限劳动合同的订立，依照第四十条的规定执行（引用提及）。", _vec(0)),
            (1, "第四十条 有下列情形之一的，用人单位提前三十日以书面形式通知劳动者本人……", _vec(1)),
        ])
        reg = await repo.create_document("L02_劳动合同法实施条例.md", "fix003-reg", 10, None)
        await repo.insert_chunks_batch(reg["id"], [
            (0, "第六条 用人单位自用工之日起超过一个月不满一年未订立书面劳动合同……", _vec(0)),
            (1, "第四十七条 本条例规定的经济补偿的月工资按照劳动者应得工资计算……", _vec(1)),
        ])
        await repo.update_status(law["id"], "READY")
        await repo.update_status(reg["id"], "READY")

        # 精确条号：必须返回“第四十条”正文所在切片（chunk 1），而非引用提及的第 14 条切片
        hit = await repo.find_law_full_text("劳动合同法", "第四十条", "第40条")
        assert hit is not None, "《劳动合同法》第四十条应命中"
        assert hit["doc_id"] == law["id"]
        assert hit["chunk_index"] == 1, "应优先返回条号位于行首的正文切片，而非引用提及切片"
        assert "第四十条" in hit["content"]

        # 条例隔离：查《劳动合同法》第四十七条不得误命中《劳动合同法实施条例》
        none = await repo.find_law_full_text("劳动合同法", "第四十七条", "第47条")
        assert none is None or "实施条例" not in none["file_name"], "《劳动合同法》查询误命中《实施条例》"
    finally:
        await pool.close()


# ------------------------------ TC-02 ------------------------------

def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def test_tc02_line_guards_static_only() -> None:
    offenders: list[str] = []
    for base, globs in ((FRONTEND_SRC, ("*.vue", "*.ts")), (BACKEND_SRC, ("*.py",))):
        for pattern in globs:
            for path in base.rglob(pattern):
                n = _line_count(path)
                if n > 200:
                    offenders.append(f"{path.relative_to(ROOT)}={n}")
    assert not offenders, f"超 200 行红线: {offenders}"

    assert _line_count(VIEW) <= 200, f"RagWorkspaceView.vue 超红线: {_line_count(VIEW)}"
    assert _line_count(REPO) <= 200, f"rag_search_repo.py 超红线: {_line_count(REPO)}"
