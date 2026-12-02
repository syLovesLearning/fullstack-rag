# fix-002-thread-order-and-citation-jump

- **状态**：Done（4 轮 0 返工完成开发、`verify.py` 全绿、Review Approved 并合入 master）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode / DeepSeek Flash

## 1. 现象与根因
1. **最新对话在最下面**：顶部是提问输入框，但 `ChatThreadPanel.vue` 使用 `[...messages].reverse()` 导致新回答排在页面最底端，交互割裂；
2. **`[2][4]` 引用角标跳转不合理**：点击 `[n]` 只改了 `highlightedIdx`，既没有自动滚动到对应来源卡片，也没有切换为该轮历史消息自身的 `sources`。

## 2. 精确契约与修改指南（纯前端，严守 `<= 200` 行，已附精确行号锚点）
- **`frontend/src/components/ChatThreadPanel.vue`（当前 94 行）**：
  - `L9`：`defineEmits<{ (e: 'cite', idx: number, msg: ChatRecord): void }>()`；
  - `L30-L34`：`onCiteClick(e: Event, msg: ChatRecord)` 中将 `msg` 一起 `emit('cite', Number(idx), msg)`；
  - `L40`：将 `v-for="msg in [...messages].reverse()"` 改为 `v-for="msg in messages"`（最新紧贴顶部输入框）；
  - `L52`：`@click="onCiteClick($event, msg)"`。
- **`frontend/src/components/RetrievalComparePanel.vue`（当前 61 行）**：
  - `L17`：在本地融合命中卡片 `<div v-for="(s, idx) in sources" ...>` 上增加 `:id="'cite-card-' + (idx + 1)"`。
- **`frontend/src/views/RagWorkspaceView.vue`（当前 186 行）**：
  - `L2`：引入 `nextTick`（`from 'vue'`）；
  - `L59`：`citeSource(idx: number, msg?: ChatRecord)`：若传入 `msg` 且 `msg.sources?.length`，将 `sources.value = msg.sources`、`pkulawSources.value = msg.pkulawSources || []`；设置 `highlightedIdx.value = idx`；随后 `void nextTick(() => document.getElementById(\`cite-card-${idx}\`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }))`。

## 3. 允许修改文件与红线
- **允许新增**：`backend/tests/test_fix_002_order_and_cite_jump.py`（静态断言 + `pnpm type-check && pnpm build`）
- **允许修改**：`frontend/src/components/ChatThreadPanel.vue`、`frontend/src/components/RetrievalComparePanel.vue`、`frontend/src/views/RagWorkspaceView.vue`、`docs/PRD.md`
- **严禁触碰**：不修改任何 `backend/src/` 代码与 `init_db.sql`；所有文件 `<= 200` 行。

## 4. 不可篡改考卷（`backend/tests/test_fix_002_order_and_cite_jump.py`）
| 用例 | 场景 | 预期结果 |
| :--- | :--- | :--- |
| TC-01 | 最新对话置顶 | 检查 `ChatThreadPanel.vue` 不再对 `messages` 做 `.reverse()` 渲染 |
| TC-02 | 来源卡片锚点与滚动 | `RetrievalComparePanel.vue` 含 `cite-card-` ID 绑定；`RagWorkspaceView.vue` `citeSource` 同步切换 `msg.sources` 并调用 `scrollIntoView` |
| TC-03 | 静态行数门禁（外部跑 `verify.py`） | pytest 内静态扫描 `frontend/src` 与 `backend/src` 行数（勿在 pytest 内递归调用 `verify.py`） | 全仓源码 `<= 200` 行，外部 `python scripts/verify.py` 全通过 |
