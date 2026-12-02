"""fix-002 对话置顶与引用角标下钻 — 不可篡改考卷（TC-01 ~ TC-03）。

契约来源：docs/backlog/fix-002-thread-order-and-citation-jump.md 第 4 节。
- TC-01 最新对话置顶（ChatThreadPanel 不再 reverse messages）
- TC-02 来源卡片锚点 + 该轮 sources 切换 + scrollIntoView
- TC-03 静态行数门禁（仅扫描；全量回归由外部 `python scripts/verify.py` 验证）
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND_SRC = ROOT / "frontend" / "src"
BACKEND_SRC = ROOT / "backend" / "src"

PANEL = FRONTEND_SRC / "components" / "ChatThreadPanel.vue"
COMPARE = FRONTEND_SRC / "components" / "RetrievalComparePanel.vue"
VIEW = FRONTEND_SRC / "views" / "RagWorkspaceView.vue"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ------------------------------ TC-01 ------------------------------

def test_tc01_newest_turn_on_top_without_reverse() -> None:
    text = _read(PANEL)
    assert "[...messages].reverse()" not in text, "ChatThreadPanel 仍在 reverse messages（最新对话会沉底）"
    assert 'v-for="msg in messages"' in text, "ChatThreadPanel 未直接按 messages（最新在前）渲染"


# ------------------------------ TC-02 ------------------------------

def test_tc02_cite_anchor_and_jump_wiring() -> None:
    compare = _read(COMPARE)
    assert "cite-card-" in compare, "来源卡片缺少 cite-card- 锚点 ID"
    assert ":id=" in compare, "锚点未通过 :id 绑定"

    panel = _read(PANEL)
    assert "emit('cite', Number(idx), msg)" in panel, "角标点击未把当前轮 msg 一并传出"
    assert "msg: ChatRecord" in panel, "emit 类型未声明 msg: ChatRecord"

    view = _read(VIEW)
    assert "nextTick" in view, "RagWorkspaceView 未引入 nextTick"
    assert "msg?.sources?.length" in view and "sources.value = msg.sources" in view, "citeSource 未切换为该轮历史 sources"
    assert "scrollIntoView" in view, "citeSource 未调用 scrollIntoView"
    assert "document.getElementById(`cite-card-${idx}`)" in view, "滚动目标未绑定 cite-card-{idx}"


# ------------------------------ TC-03 ------------------------------

def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def test_tc03_line_guards_static_only() -> None:
    offenders: list[str] = []
    for base, globs in ((FRONTEND_SRC, ("*.vue", "*.ts")), (BACKEND_SRC, ("*.py",))):
        for pattern in globs:
            for path in base.rglob(pattern):
                n = _line_count(path)
                if n > 200:
                    offenders.append(f"{path.relative_to(ROOT)}={n}")
    assert not offenders, f"超 200 行红线: {offenders}"

    assert _line_count(VIEW) <= 200, f"RagWorkspaceView.vue 超红线: {_line_count(VIEW)}"
