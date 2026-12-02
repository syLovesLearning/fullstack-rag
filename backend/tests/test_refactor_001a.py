"""001A 拆分超 200 行核心模块 — 不可篡改考卷（TC-01 ~ TC-05）。

契约来源：docs/backlog/001a_split_oversized_files.md 第 4 节。
- TC-01 200 行红线门禁
- TC-02 RagRepo 向后兼容（4 路检索 + 11 个 CRUD 方法）
- TC-03 rag_service 导出兼容（别名即同一函数，输出完全一致）
- TC-04 fuse_rrf 纯函数：四路去重合并、RRF 降序截断、法条保底、law_weight 生效
- TC-05 全量零回归由 `make test` 整体运行验证；本文件另含旧测试防删改守护用例
"""

import ast
from pathlib import Path
from uuid import uuid4

from src.repositories.rag_repo import RagRepo
from src.repositories.rag_search_repo import RagSearchMixin
from src.schemas.rag import SourceChunk
from src.services.rag_fusion import chunk_reference, format_citations, fuse_rrf
from src.services.rag_service import RagService, _chunk_reference, _format_citations

BACKEND = Path(__file__).resolve().parents[1]
SRC_DIR = BACKEND / "src"
TEST_DIR = BACKEND / "tests"

SEARCH_METHODS = [
    "search_vector", "search_bm25", "search_law_chunks", "search_cases_by_articles",
]
CRUD_METHODS = [
    "get_document", "get_by_hash", "create_document", "update_case_extract",
    "list_documents", "list_chunks", "sample_chunks", "update_status",
    "clear_chunks", "insert_chunks_batch", "delete_document",
]
TARGET_FILES = [
    "repositories/rag_repo.py", "repositories/rag_search_repo.py",
    "services/rag_service.py", "services/rag_fusion.py",
]


# ---------- TC-01：200 行红线门禁 ----------

def test_tc01_all_src_files_within_200_lines() -> None:
    offenders: list[str] = []
    for py in SRC_DIR.rglob("*.py"):
        line_count = len(py.read_text(encoding="utf-8").splitlines())
        if line_count > 200:
            offenders.append(f"{py.relative_to(BACKEND)}={line_count}")
    assert not offenders, (
        f"[LINE_LIMIT] 后端超 200 行红线 | files={offenders}\n"
        f"修复指引=拆分子模块保持 <=200 行，严禁修改本阈值绕过\n"
        f"复检命令=pytest tests/test_refactor_001a.py -q"
    )
    for rel in TARGET_FILES:
        n = len((SRC_DIR / rel).read_text(encoding="utf-8").splitlines())
        assert n <= 200, f"[LINE_LIMIT] {SRC_DIR / rel}={n} > 200（严禁修改本阈值绕过）"


# ---------- TC-02：RagRepo 向后兼容 ----------

def test_tc02_rag_repo_backward_compatible() -> None:
    assert issubclass(RagRepo, RagSearchMixin)
    for name in SEARCH_METHODS + CRUD_METHODS:
        assert callable(getattr(RagRepo, name)), f"RagRepo 缺失公开方法: {name}"
    # __init__ 签名不变：仅接收 pool 并挂为 self._pool（不触连数据库）
    repo = RagRepo(object())  # type: ignore[arg-type]
    for name in SEARCH_METHODS + CRUD_METHODS:
        assert callable(getattr(repo, name)), f"RagRepo 实例方法不可调用: {name}"


# ---------- TC-03：rag_service 导出兼容 ----------

def _chunk(content: str, file_name: str = "x.md", idx: int = 0) -> SourceChunk:
    return SourceChunk(
        chunk_id=uuid4(), doc_id=uuid4(), file_name=file_name, chunk_index=idx,
        score=0.5, content=content,
    )


def test_tc03_rag_service_exports_identical() -> None:
    # 别名必须是同一个函数对象（re-export 而非重新包装）
    assert _chunk_reference is chunk_reference
    assert _format_citations is format_citations
    ch = _chunk("中华人民共和国劳动合同法 第四十七条 经济补偿 https://www.pkulaw.com/chl/x.html")
    assert _chunk_reference(ch) == chunk_reference(ch)
    assert _format_citations([ch], limit=1) == format_citations([ch], limit=1)
    # 编排类公开方法仍在，且 _fuse_rrf 为对 fuse_rrf 的纯委托（self 不参与计算，可传 None）
    assert callable(RagService.retrieve) and callable(RagService.ask)
    delegated = RagService._fuse_rrf(None, [], [], [], [], 60, 5, 0.0, [])  # type: ignore[arg-type]
    direct = fuse_rrf([], [], [], [], 60, 5, 0.0, [])
    assert [s.chunk_id for s in delegated] == [s.chunk_id for s in direct]


# ---------- TC-04：fuse_rrf 纯函数 ----------

def _row(file_name: str, idx: int, score: float, content: str = "正文内容") -> dict:
    return {
        "chunk_id": uuid4(), "doc_id": uuid4(), "file_name": file_name,
        "chunk_index": idx, "score": score, "content": content,
    }


def test_tc04_fuse_rrf_merge_dedup_order_and_law_floor() -> None:
    v1 = _row("(2021)京01民终1号.md", 0, 0.91)
    v2 = _row("(2021)京01民终2号.md", 1, 0.90)
    v3 = _row("(2021)京01民终3号.md", 2, 0.89)
    v2_bm = {**v2, "score": 2.5}  # 同一 chunk_id 走 BM25 通道，必须去重合并
    b1 = _row("(2021)沪01民终4号.md", 0, 2.4)
    law = _row("L劳动合同法.md", 0, 0.8, content="[法条:第四十七条]")

    out = fuse_rrf([v1, v2, v3], [v2_bm, b1], [law], [], 60, 3, 0.35, [])
    ids = [str(s.chunk_id) for s in out]

    assert len(out) == 3  # top_k 截断（5 个唯一 chunk → 3）
    assert len(set(ids)) == 3  # 跨路去重，v2 只出现一次
    # 法条保底置顶，其后按 RRF 分数降序：v2(vec#2 + bm25#1) > v1(vec#1) > b1/v3
    assert ids == [str(law["chunk_id"]), str(v2["chunk_id"]), str(v1["chunk_id"])]
    merged_v2 = next(s for s in out if s.chunk_id == v2["chunk_id"])
    assert merged_v2.vector_rank == 2 and merged_v2.bm25_rank == 1
    assert merged_v2.vector_score == 0.9 and merged_v2.bm25_score == 2.5
    assert merged_v2.score == round(1.0 / 62 + 1.0 / 61, 5)
    scores = [s.score for s in out]
    assert scores == sorted(scores, reverse=True)


def test_tc04_fuse_rrf_law_weight_takes_effect() -> None:
    x1 = _row("(2021)粤01民终9号.md", 0, 0.9)
    x1_link = {**x1, "score": 0.75}  # 法条→案例通道命中同一 chunk
    anchors = ["《中华人民共和国劳动合同法》第四十一条"]

    def run(weight: float) -> SourceChunk:
        out = fuse_rrf([x1], [], [], [x1_link], 60, 3, weight, anchors)
        assert len(out) == 1
        return out[0]

    low, high = run(0.35), run(2.0)
    assert low.law_link_score == round(0.35 / 61, 5)
    assert high.law_link_score == round(2.0 / 61, 5)
    assert low.score == round(1.0 / 61 + round(0.35 / 61, 5), 5)
    assert high.score == round(1.0 / 61 + round(2.0 / 61, 5), 5)
    assert high.score > low.score  # law_weight 真实影响最终 RRF 分数
    assert high.linked_articles == anchors


# ---------- TC-05：旧测试防删改守护（全量零回归以 make test 输出为准） ----------

def test_tc05_legacy_test_files_intact_35_cases() -> None:
    expected = {
        "test_unit_core.py": 18,
        "test_api_routes.py": 9,
        "test_repo_db.py": 6,
        "test_api_smoke.py": 2,
    }
    total = 0
    for fname, count in expected.items():
        tree = ast.parse((TEST_DIR / fname).read_text(encoding="utf-8"))
        n = sum(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")
            for node in ast.walk(tree)
        )
        assert n == count, (
            f"[LEGACY_TEST_GUARD] {TEST_DIR / fname} 用例数被改动: {n} != {count}\n"
            f"修复指引=恢复被删改的旧测试用例，严禁修改或放宽历史测试绕过\n"
            f"复检命令=pytest tests/test_refactor_001a.py -q"
        )
        total += n
    assert total == 35
