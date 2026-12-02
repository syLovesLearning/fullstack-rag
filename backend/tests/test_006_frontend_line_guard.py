"""006 多会话线程与富文本引用 — 不可篡改考卷（TC-01 ~ TC-04）。

契约来源：docs/backlog/006-multi-turn-chat-threads-and-rich-citations.md 第 4 节。
TC-01~TC-03：通过 Node（type stripping）直接执行前端真实 TS 模块做硬断言；
TC-04：`pnpm build` 0 error + 全仓前后端源码行数门禁（含 RagWorkspaceView.vue）。

说明：`pnpm type-check` 存在 3 处 006 之前的既有前端类型错误（client.ts:15 import.meta.env、
LaborLawSpecialView.vue:52 与旧 RagWorkspaceView 的 res 类型），其中 2 处在 006 红线外、严禁触碰，
故不作为本考卷硬断言，已上报 Gemini 裁决；本测试覆盖 `pnpm build` 与行数红线。
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
FRONTEND_SRC = FRONTEND / "src"
BACKEND_SRC = ROOT / "backend" / "src"

PREFIX = """
const store = {};
globalThis.localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; },
};
"""


def _run_node(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["node", "--input-type=module", "-e", PREFIX + code],
        cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8", timeout=120,
    )


def _node_ok(label: str, code: str) -> None:
    proc = _run_node(code)
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    assert proc.returncode == 0, f"{label} node 断言失败\nSTDOUT={out}\nSTDERR={err}"
    assert f"{label}_OK" in out, f"{label} 未输出通过标志\nSTDOUT={out}\nSTDERR={err}"


# ------------------------------ TC-01 ------------------------------

def test_tc01_multi_thread_context_isolation() -> None:
    code = """
    const mk = (q, a) => ({ mode: 'ask', question: q, answer: a, metaInfo: '', elapsedMs: 1,
      rewrittenQuery: null, refused: false, mcpFallback: false, traces: [], sources: [], pkulawSources: [] });
    const { useChatHistory } = await import('./src/composables/useChatHistory.ts');
    const u = useChatHistory();
    u.addRecord(mk('线程A：未签合同双倍工资', 'A答'));       // 默认线程 = 线程 A
    const threadB = u.createThread();                        // 切到线程 B
    u.addRecord(mk('线程B：经济补偿金', 'B答'));
    if (threadB.id !== u.activeThreadId.value) throw new Error('切换线程失败');
    const payload = u.buildHistoryPayload();
    const joined = JSON.stringify(payload);
    if (!joined.includes('经济补偿金')) throw new Error('线程B payload 缺失 B 内容');
    if (joined.includes('未签合同双倍工资')) throw new Error('线程A 内容泄漏到线程B');
    console.log('TC01_OK', joined);
    """
    _node_ok("TC01", code)


# ------------------------------ TC-02 ------------------------------

def test_tc02_rich_text_xss_safe_and_citations() -> None:
    code = """
    const { escapeHtml, renderRichText } = await import('./src/utils/richCitation.ts');
    const esc = escapeHtml('<script>alert(1)</script>');
    if (esc.includes('<script>')) throw new Error('XSS 未转义');
    if (!esc.includes('&lt;script&gt;')) throw new Error('缺少转义实体');
    const bold = renderRichText('依据 **关键法条** 判决');
    if (!bold.includes('<strong>关键法条</strong>')) throw new Error('加粗未渲染');
    const lists = renderRichText('- 无序项\\n1. 有序项');
    if (!lists.includes('<li class="md-ul">无序项</li>')) throw new Error('无序列表未渲染');
    if (!lists.includes('<li class="md-ol" value="1">有序项</li>')) throw new Error('有序列表未渲染');
    const cite = renderRichText('依据 [1] 与法条 [2]');
    if (!cite.includes('class="cite-pill" data-idx="1"')) throw new Error('引用角标未渲染');
    console.log('TC02_OK');
    """
    _node_ok("TC02", code)


# ------------------------------ TC-03 ------------------------------

def test_tc03_legacy_history_migration() -> None:
    code = """
    const mk = (q, a) => ({ id: String(Date.now()) + Math.random(), createdAt: 'x', mode: 'ask',
      question: q, answer: a, metaInfo: '', elapsedMs: 1, rewrittenQuery: null, refused: false,
      mcpFallback: false, traces: [], sources: [], pkulawSources: [] });
    store['fullstack_rag_chat_history_v1'] = JSON.stringify([mk('旧问题一', '旧答一'), mk('旧问题二', '旧答二')]);
    const { useChatHistory } = await import('./src/composables/useChatHistory.ts');
    const u = useChatHistory();
    if (u.threads.value.length !== 1) throw new Error('应迁移为单默认线程');
    if (u.activeThread.value.messages.length !== 2) throw new Error('迁移应完整保留历史条数');
    console.log('TC03_OK', u.threads.value.length, u.activeThread.value.messages.length);
    """
    _node_ok("TC03", code)


# ------------------------------ TC-04 ------------------------------

def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def test_tc04_build_ok_and_all_sources_within_200_lines() -> None:
    # 前端构建 0 error（vite build 不做类型检查；type-check 既有错误见文件头说明）
    # shell=True 使 Windows 通过 PATHEXT 解析 pnpm.cmd，macOS/Linux 兼容 pnpm shim
    build = subprocess.run(
        "pnpm build", cwd=FRONTEND, capture_output=True, text=True, encoding="utf-8",
        timeout=300, shell=True,
    )
    out = (build.stdout or "").strip()
    err = (build.stderr or "").strip()
    assert build.returncode == 0, (
        f"[FRONTEND_BUILD] 失败 | scope={FRONTEND}\n"
        f"错因={err or out}\n"
        f"修复指引=检查前端编译错误，严禁修改或放宽本测试绕过\n"
        f"复检命令=pnpm build"
    )

    offenders: list[str] = []
    for base, globs in ((FRONTEND_SRC, ("*.vue", "*.ts")), (BACKEND_SRC, ("*.py",))):
        for g in globs:
            for p in base.rglob(g):
                n = _line_count(p)
                if n > 200:
                    offenders.append(f"{p.relative_to(ROOT)}={n}")
    assert not offenders, (
        f"[LINE_LIMIT] 超 200 行红线 | files={offenders}\n"
        f"修复指引=拆分子模块/子组件控制单文件 <=200 行，严禁修改本阈值或删注释绕过\n"
        f"复检命令=pytest tests/test_006_frontend_line_guard.py -q"
    )

    rwv = _line_count(FRONTEND_SRC / "views" / "RagWorkspaceView.vue")
    assert rwv <= 200, (
        f"[LINE_LIMIT] {FRONTEND_SRC / 'views' / 'RagWorkspaceView.vue'}={rwv} > 200\n"
        f"修复指引=拆出子组件或样式，严禁修改本阈值绕过"
    )