# 013b-ima-case-cards-ui

- **状态**：Done（6 轮 0 返工完成开发、`verify.py` 全绿、Review Approved 并合入 `master`）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode

## 1. 目标与背景
在前端工作台接入 `013a` 的 `answer_style="synthesis"`（全景案例归纳）模式，并将 `case_cards` 渲染为直观易读的「法条卡 + 案例卡」视图。

## 2. 精确契约
- **新建 `frontend/src/components/CaseCardsPanel.vue`**（`<= 110` 行）：接收 `cards: CaseCard[]`，分组展示法条卡片与案例卡片（胜败立场徽章、法条胶囊、关键事实、判项金额），支持折叠。
- **修改 `frontend/src/api/ragClient.ts`**（注意当前 191/200，净增 `<= 6` 行）：新增 `CaseCard` 接口、`RetrieveResponse.case_cards?: CaseCard[]`。
- **修改 `frontend/src/composables/useChatHistory.ts` & `ChatThreadPanel.vue` & `RagWorkspaceView.vue`**：
  - `ChatRecord` 增加 `caseCards?: CaseCard[]`；`RagWorkspaceView.vue` 增加 `answerStyle` 切换（`标准问答` / `全景归纳`），`ChatThreadPanel.vue` 在气泡下方渲染 `<CaseCardsPanel>`。

## 3. 允许修改文件与红线
- **允许新增**：`frontend/src/components/CaseCardsPanel.vue`、`backend/tests/test_013b_case_cards_ui.py`
- **允许修改**：`frontend/src/api/ragClient.ts`、`frontend/src/composables/useChatHistory.ts`、`frontend/src/components/ChatThreadPanel.vue`、`frontend/src/views/RagWorkspaceView.vue`
- **严禁触碰**：禁止修改任何 `backend/src/` 与 `init_db.sql`；所有文件 `<= 200` 行。
