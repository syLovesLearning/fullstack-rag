"""012c 前端线程同步 — 不可篡改考卷（TC-01 ~ TC-02，ACI 路标）。

- TC-01 无 Token 兼容：Node（type stripping）直接执行 `useChatHistory()`，禁止网络调用，兼容旧 localStorage 迁移与线程隔离
- TC-02 客户端与行数门禁：chatClient.ts 导出 4 个 API 函数；三份前端文件行数达标 + RagWorkspaceView 已传 token
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
FRONTEND_SRC = FRONTEND / "src"

CLIENT = FRONTEND_SRC / "api" / "chatClient.ts"
COMPOSABLE = FRONTEND_SRC / "composables" / "useChatHistory.ts"
VIEW = FRONTEND_SRC / "views" / "RagWorkspaceView.vue"

PREFIX = """
const store = {};
globalThis.localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; },
};
globalThis.fetch = () => { throw new Error('network-disabled-in-tc01'); };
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
    assert proc.returncode == 0, f"[{label}] node 断言失败 | scope={FRONTEND}\nSTDOUT={out}\nSTDERR={err}"
    assert f"{label}_OK" in out, f"[{label}] 未输出通过标志\nSTDOUT={out}\nSTDERR={err}"


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


# ------------------------------ TC-01 ------------------------------

def test_tc01_no_token_stays_local_only() -> None:
    code = """
    const mk = (q, a) => ({ id: String(Date.now()) + Math.random(), createdAt: 'x', mode: 'ask',
      question: q, answer: a, metaInfo: '', elapsedMs: 1, rewrittenQuery: null, refused: false,
      mcpFallback: false, traces: [], sources: [], pkulawSources: [] });
    store['fullstack_rag_chat_history_v1'] = JSON.stringify([mk('旧问题一', '旧答一'), mk('旧问题二', '旧答二')]);
    const { useChatHistory } = await import('./src/composables/useChatHistory.ts');
    const u = useChatHistory();                      // 无 token：不得触发任何网络
    if (u.threads.value.length !== 1) throw new Error('应迁移为单默认线程');
    if (u.activeThread.value.messages.length !== 2) throw new Error('迁移应完整保留 2 条历史');
    const b = u.createThread();
    u.addRecord(mk('线程B：经济补偿金', 'B答'));
    if (b.id !== u.activeThreadId.value) throw new Error('切换线程失败');
    const joined = JSON.stringify(u.buildHistoryPayload());
    if (!joined.includes('经济补偿金')) throw new Error('线程B payload 缺失');
    if (joined.includes('旧问题一')) throw new Error('旧线程内容泄漏到线程 B');
    console.log('TC01_OK', joined.length);
    """
    _node_ok("TC01", code)


# ------------------------------ TC-02 ------------------------------

def test_tc02_client_exports_and_line_guards() -> None:
    client_text = CLIENT.read_text(encoding="utf-8")
    for name in ("listThreads", "createThreadApi", "appendThreadMessageApi", "deleteThreadApi"):
        assert f"export const {name}" in client_text, (
            f"[CLIENT_EXPORTS] chatClient.ts 缺少导出 {name} | scope={CLIENT}\n"
            f"修复指引=按 012c 契约补齐 4 个 API 封装函数"
        )

    assert _line_count(CLIENT) <= 65, (
        f"[LINE_LIMIT] chatClient.ts={_line_count(CLIENT)} > 65 | scope={CLIENT}"
    )
    assert _line_count(COMPOSABLE) <= 200, (
        f"[LINE_LIMIT] useChatHistory.ts={_line_count(COMPOSABLE)} > 200 | scope={COMPOSABLE}\n"
        f"修复指引=拆分子模块控制行数，严禁删注释/放宽阈值绕过"
    )
    view_lines = _line_count(VIEW)
    assert view_lines <= 200, f"[LINE_LIMIT] RagWorkspaceView.vue={view_lines} > 200 | scope={VIEW}"

    view_text = VIEW.read_text(encoding="utf-8")
    assert "useChatHistory(props.token)" in view_text, (
        f"[WIRING] RagWorkspaceView.vue 未改传 props.token | scope={VIEW}\n"
        f"修复指引=仅将 useChatHistory() 改为 useChatHistory(props.token)，净增 0 行"
    )
