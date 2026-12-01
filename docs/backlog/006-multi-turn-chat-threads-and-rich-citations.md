# 006-multi-turn-chat-threads-and-rich-citations

- **状态**：Done（已完成开发、全量测试与构建验证，合入 `master`）
- **提出日期**：2026-12-01
- **责任分工**：规约 / 考卷 / Code Review / 合入 = Gemini ｜ 编码 / 单测 / 跑测 / `pack_review.py` 交付 = ZCode

## 1. 目标与背景（Why）
当前「双路问答 & Trace」页签采用单次表单提交与覆盖刷新模式，新提问会直接顶掉上一轮答案，且不同咨询主题混杂在同一个扁平历史列表里；同时模型输出的法条、案例与 `[1]`、`[2]` 引用角标仅以纯文本展示，无法点击联动查看对应切片原文。

本单在**纯前端状态改造（不改后端接口与数据库）**的前提下，将工作台升级为**多会话线程（Chat Threads）+ 上下滚动对话流 + 轻量安全 Markdown 富文本与引用角标下钻**。

## 2. 契约与架构设计（Contract — 严守单文件 `<= 200` 行）
- **会话线程状态管理（重构 `frontend/src/composables/useChatHistory.ts`，`<= 200` 行）**：
  - 数据结构升级为 `ChatThread { id, title, updatedAt, messages: ChatRecord[] }`（默认自动创建一条「默认咨询会话」，支持新建线程、自动用首条提问命名、切换线程、删除线程）；
  - 兼容迁移旧版 `fullstack_rag_chat_history_v1` 数据，持久化至 `fullstack_rag_threads_v1`（最多保留 10 个线程、每线程最多 20 轮对话）；
  - `buildHistoryPayload()` 仅提取**当前活跃线程**最近 3 轮（最多 6 条 `{role, content}`）传给 `AskRequest.history`，彻底杜绝跨话题上下文串味。
- **对话气泡流与轻量富文本组件（新增 `frontend/src/components/ChatThreadPanel.vue` 与 `frontend/src/utils/richCitation.ts`，均 `<= 200` 行）**：
  - `richCitation.ts`：纯函数（不引入重型 Markdown 库），先做 HTML 转义防 XSS，再安全渲染标题（`###`）、加粗（`**...**`）、有序/无序列表及可点击的引用角标 `<button class="cite-pill" data-idx="1">[1]</button>`；
  - `ChatThreadPanel.vue`：渲染当前线程的上下滚动对话流（用户气泡 + 助手富文本回答气泡），每条助手气泡内置可点击 `[n]` 角标（点击高亮对应片段）及独立「查看本轮 Trace」折叠胶囊。
- **工作台接入（修改 `frontend/src/views/RagWorkspaceView.vue`，严格保持 `<= 200` 行）**：
  - 左侧历史区升级为「会话线程列表（新建 / 切换 / 删除）」；主区域由单次覆写卡片替换为 `<ChatThreadPanel>` 对话流。

## 3. 改动范围与红线（Scope & Non-Goals）
- **允许新增**：`frontend/src/components/ChatThreadPanel.vue`、`frontend/src/utils/richCitation.ts`、`backend/tests/test_006_frontend_line_guard.py`
- **允许修改**：`frontend/src/composables/useChatHistory.ts`、`frontend/src/components/RetrievalComparePanel.vue`、`frontend/src/views/RagWorkspaceView.vue`、`docs/CODE_INDEX.md`、`docs/PRD.md`
- **严禁触碰的红线**：不修改任何后端 `backend/src/` 业务代码与 `init_db.sql`，不新增重型第三方富文本依赖；所有源码文件严格 `<= 200` 行。

## 4. 不可篡改的考卷（Test Spec）
| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） |
| :--- | :--- | :--- | :--- |
| TC-01 | 多线程上下文隔离 | 在线程 A 提问“未签合同双倍工资”，切到线程 B 提问“经济补偿金”，再调用 `buildHistoryPayload()` | 线程 B 的 `history` 仅包含线程 B 消息，零泄漏线程 A 内容 |
| TC-02 | 富文本渲染与 XSS 防护 | 输入含 `<script>alert(1)</script>`、`**关键法条**` 与 `[1]` 角标的回答文本 | `<script>` 被安全转义为 `&lt;script&gt;`，`**关键法条**` 转为 `<strong>`，`[1]` 转为可点击角标节点 |
| TC-03 | 旧版历史平滑迁移 | `localStorage` 仅存在旧版 `fullstack_rag_chat_history_v1` 数组时初始化 `useChatHistory` | 自动迁移为默认线程且历史对话条数完整保留 |
| TC-04 | 200 行红线 & 前端构建 | 运行 `pnpm type-check && pnpm build` 与 `make test` | 构建 0 error，全仓前后端源码文件（含 `RagWorkspaceView.vue`）均 `<= 200` 行 |
