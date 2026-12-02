# 012c-chat-threads-frontend-sync

- **状态**：Done（5 轮完成开发、2 轮自修通过 `verify.py`、Review Approved 并合入 master）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode

## 1. 目标与背景
将前端 `useChatHistory.ts` 接入 `/api/v1/rag/threads`，实现跨设备/清缓存持久化，同时保留 `localStorage` 作为离线降级缓存。

## 2. 精确契约
- **新建 `frontend/src/api/chatClient.ts`**（`<= 65` 行）：封装 `listThreads`、`createThreadApi`、`appendThreadMessageApi`、`deleteThreadApi`。
- **修改 `frontend/src/composables/useChatHistory.ts`**（严格 `<= 200` 行）：
  - `useChatHistory(token?: string)` 接收可选 `token`；
  - 有 `token` 时初始化异步调用 `listThreads(token)` 合并/同步服务端线程；新建、删除、消息完成（`patchRecord(..., save=true)` 且非流式）时异步同步后端，网络失败静默保留本地缓存；
  - 无 `token`（或 Node 单测）时保持现有 `localStorage` 行为 100% 兼容。
- **修改 `frontend/src/views/RagWorkspaceView.vue`**（严守 `<= 200` 行，零新增行）：仅将 `useChatHistory()` 改为 `useChatHistory(props.token)`。

## 3. 允许修改文件与红线
- **允许新增**：`frontend/src/api/chatClient.ts`、`backend/tests/test_012c_chat_sync.py`
- **允许修改**：`frontend/src/composables/useChatHistory.ts`、`frontend/src/views/RagWorkspaceView.vue`
- **严禁触碰**：禁止修改任何 `backend/src/` 与 `init_db.sql`。

## 4. 不可篡改考卷（`backend/tests/test_012c_chat_sync.py`）
| 用例 | 场景 | 预期结果 |
| :--- | :--- | :--- |
| TC-01 | 无 Token 兼容 | Node 直接执行 `useChatHistory()` 不依赖网络，兼容旧版 `localStorage` 迁移与隔离 |
| TC-02 | 客户端与行数门禁 | `chatClient.ts` 导出 4 个 API 函数；`useChatHistory.ts` 与 `RagWorkspaceView.vue` 均 `<= 200` 行 |
