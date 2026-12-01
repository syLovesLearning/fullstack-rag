# 005-全链路 Trace 诊断与会话历史、知识库分页懒加载及图谱完整法条正文

- **状态**：Done（已完成前后端开发、考卷落地、200 行红线校验与 `fullstack-rag-v3.zip` 打包交付）
- **提出日期**：2026-12-01
- **责任分工**：规约 / 编码 / 单测 / 打包 = Gemini ｜ 本地全量回归验证与合入 = User

## 1. 目标与背景（Why）
1. **首屏与大数据量性能优化**：使用 `defineAsyncComponent` 懒加载子视图，将本地知识库收拢为独立分页菜单，为案例台账增加分页与检索过滤。
2. **Trace 诊断与多轮聊天历史**：升级 `TracePanel.vue` 展示耗时占比、改写/拒答/降级摘要与一键复制；新增 `useChatHistory.ts` 持久化最近 20 轮对话及 Trace，支持点击回放并自动携带最近 6 条上下文触发 002 多轮指代改写。
3. **004 图谱补齐完整法条正文**：`LawGraphService` 联动 `RagSearchMixin.find_law_full_text` 反查知识库已入库的实体法条完整条文，在图谱中栏与右栏展示条文正文与来源切片。

## 2. 契约与实现摘要
- `GET /api/v1/rag/documents`：支持可选 `page`、`page_size`、`keyword`、`doc_type`（`all|law|case`），传 `page` 返回 `PagedDocumentsOut`，无参保持返回 `list[DocumentOut]` 向后兼容。
- `GET /api/v1/rag/law-graph`：`LawNode` 新增 `full_text`、`source_file`、`source_chunk_index`。
- `RagService.ask()`：`6_llm_generate` Trace 补充 `context_chunks` 与 `answer_chars`。
- 前端新增 `KnowledgeBaseView.vue`、`useChatHistory.ts`，升级 `TracePanel.vue`、`CaseTableView.vue`、`LawCaseGraphView.vue`、`RagWorkspaceView.vue`。
