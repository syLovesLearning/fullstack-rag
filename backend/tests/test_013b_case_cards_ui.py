"""013b IMA 案例卡片 UI 接线 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。

- TC-01 ragClient 契约：新增 CaseCard 接口（对齐后端 013a snake_case 字段）与 RetrieveResponse.case_cards?，
  ragClient.ts 净增 <= 6 行（191 -> <=197）
- TC-02 无 Token 兼容：Node（type stripping）直接执行 useChatHistory()，ChatRecord.caseCards 随 addRecord
  完整保留，禁止任何网络调用
- TC-03 组件/接线/行数门禁：CaseCardsPanel.vue（<=110 行，法条卡/案例卡分组、立场徽章、法条胶囊、
  关键事实、判项、折叠），ChatThreadPanel 气泡下渲染，RagWorkspaceView answerStyle 切换与 answer_style 载荷
"""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
FRONTEND_SRC = FRONTEND / "src"

CLIENT = FRONTEND_SRC / "api" / "ragClient.ts"
COMPOSABLE = FRONTEND_SRC / "composables" / "useChatHistory.ts"
PANEL = FRONTEND_SRC / "components" / "CaseCardsPanel.vue"
THREAD_PANEL = FRONTEND_SRC / "components" / "ChatThreadPanel.vue"
VIEW = FRONTEND_SRC / "views" / "RagWorkspaceView.vue"

PREFIX = """
const store = {};
globalThis.localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; },
};
globalThis.fetch = () => { throw new Error('network-disabled-in-tc02'); };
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

def test_tc01_rag_client_case_card_contract() -> None:
    text = CLIENT.read_text(encoding="utf-8")
    assert "export interface CaseCard {" in text, (
        f"[CONTRACT] ragClient.ts 缺少 CaseCard 接口 | scope={CLIENT}\n"
        f"修复指引=按 013b 契约新增 CaseCard（与后端 src/schemas/rag.py snake_case 字段对齐）"
    )
    for field in ("doc_id", "file_name", "card_type", "favor_party", "favor_reason",
                  "citations", "key_facts", "outcomes"):
        assert field in text, f"[CONTRACT] CaseCard 缺少字段 {field} | scope={CLIENT}"
    assert "'case' | 'law'" in text, "[CONTRACT] card_type 应为 'case' | 'law' 联合字面量"
    assert "case_cards?: CaseCard[]" in text, (
        f"[CONTRACT] RetrieveResponse 缺少可选 case_cards?: CaseCard[] | scope={CLIENT}"
    )
    lines = _line_count(CLIENT)
    assert lines <= 197, (
        f"[LINE_LIMIT] ragClient.ts={lines} > 197（基线 191 + 净增上限 6）| scope={CLIENT}\n"
        f"修复指引=压缩接口为多行同列声明，严禁删改既有 API 封装"
    )


# ------------------------------ TC-02 ------------------------------

def test_tc02_no_token_case_cards_round_trip() -> None:
    code = """
    const { useChatHistory } = await import('./src/composables/useChatHistory.ts');
    const u = useChatHistory();                      // 无 token：不得触发任何网络
    const cards = [
      { doc_id: 'd1', file_name: 'L01_劳动合同法.md', card_type: 'law', favor_party: 'unknown',
        favor_reason: '', citations: ['《劳动合同法》第47条'], key_facts: [], outcomes: [] },
      { doc_id: 'd2', file_name: '(2021)京01民终1234号.md', card_type: 'case', favor_party: 'employee',
        favor_reason: '未足额支付加班费', citations: ['《劳动合同法》第47条'],
        key_facts: ['周末加班 12 天'], outcomes: ['判决支付 2.4 万元'] },
    ];
    const rec = u.addRecord({
      mode: 'ask', question: '加班费怎么主张', answer: '全景归纳回答', metaInfo: '', elapsedMs: 12,
      rewrittenQuery: null, refused: false, mcpFallback: false, traces: [], sources: [],
      pkulawSources: [], caseCards: cards,
    });
    if (!rec.caseCards || rec.caseCards.length !== 2) throw new Error('caseCards 未随 ChatRecord 保留');
    if (rec.caseCards[0].card_type !== 'law' || rec.caseCards[1].favor_party !== 'employee') {
      throw new Error('caseCards 字段内容被破坏');
    }
    const persisted = JSON.parse(store['fullstack_rag_threads_v1']);
    const saved = persisted[0].messages[0].caseCards;
    if (!saved || saved[1].outcomes[0] !== '判决支付 2.4 万元') throw new Error('caseCards 未持久化到本地线程');
    console.log('TC02_OK', saved.length);
    """
    _node_ok("TC02", code)


# ------------------------------ TC-03 ------------------------------

def test_tc03_panel_wiring_and_line_guards() -> None:
    assert PANEL.is_file(), f"[MISSING] 未创建 CaseCardsPanel.vue | scope={PANEL}"
    panel = PANEL.read_text(encoding="utf-8")
    for marker in ("cards: CaseCard[]", "card_type === 'law'", "card_type !== 'law'",
                   "favor_party", "c.citations", "c.key_facts", "c.outcomes",
                   "collapsed"):
        assert marker in panel, (
            f"[PANEL] CaseCardsPanel.vue 缺少契约元素 {marker} | scope={PANEL}\n"
            f"修复指引=法条卡/案例卡按 card_type 分组，渲染立场徽章/法条胶囊/关键事实/判项，并支持折叠"
        )

    thread = THREAD_PANEL.read_text(encoding="utf-8")
    assert "import CaseCardsPanel from './CaseCardsPanel.vue'" in thread, (
        f"[WIRING] ChatThreadPanel.vue 未导入 CaseCardsPanel | scope={THREAD_PANEL}"
    )
    assert "<CaseCardsPanel" in thread and ":cards=\"msg.caseCards\"" in thread, (
        f"[WIRING] ChatThreadPanel.vue 未在气泡下绑定 :cards=\"msg.caseCards\" | scope={THREAD_PANEL}"
    )

    view = VIEW.read_text(encoding="utf-8")
    assert "answerStyle" in view, f"[WIRING] RagWorkspaceView.vue 缺少 answerStyle 状态 | scope={VIEW}"
    assert "标准问答" in view and "全景归纳" in view, (
        f"[WIRING] RagWorkspaceView.vue 缺少 标准问答/全景归纳 切换选项 | scope={VIEW}"
    )
    assert "answer_style: answerStyle.value" in view, (
        f"[WIRING] payload 未上送 answer_style: answerStyle.value | scope={VIEW}"
    )
    assert "m.caseCards = res.case_cards || []" in view, (
        f"[WIRING] retrieval 帧未把 case_cards 写回 ChatRecord.caseCards | scope={VIEW}"
    )

    caps = (
        (PANEL, 110), (CLIENT, 197), (COMPOSABLE, 200), (THREAD_PANEL, 200), (VIEW, 200),
    )
    for path, cap in caps:
        n = _line_count(path)
        assert n <= cap, f"[LINE_LIMIT] {path.name}={n} > {cap} | scope={path}"
