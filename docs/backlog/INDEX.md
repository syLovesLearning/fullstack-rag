# BACKLOG INDEX — 任务单与缺陷修订单总览（自动生成）

> 勿手动编辑。运行 `python scripts/gen_code_index.py` 或 `python scripts/verify.py` 自动刷新。
> 命名规范：新功能单 `0xx-kebab-name.md`；契约/跨模块缺陷单 `fix-0xx-short-name.md`。

| 文件 | 状态 | 标题摘要 |
| :--- | :--- | :--- |
| `001-split-oversized-files-and-agentic-rag.md` | Done（已拆解为 `001a` 与 `002` 并全部合入） | 001-拆分超长文件与检索智能体化规划 |
| `001a_split_oversized_files.md` | Done（已完成重构、考卷验证并合入 master） | 001A-拆分超 200 行核心模块（纯重构零行为变更） |
| `002_agentic_rag_refusal_and_mcp.md` | Done（已施工、Review Approved 并收口） | 002-Agentic RAG：多轮指代改写、低分拒答护栏与自动 MCP 兜底 |
| `003_bm25_cross_platform_and_rerank.md` | Done（已施工、Review Approved 并合入 master） | 003-跨平台中文 BM25 加固与可选 Rerank 精排层 |
| `004_law_case_graph_view.md` | Done（已由 Gemini 完成编码、单测、200 行红线校验与增量包 `fullstack-rag-v2.zip` 交付） | 004-法条→案例关联图谱与裁判逻辑下钻页面 |
| `005_trace_history_kb_paging_and_full_law.md` | Done（已完成前后端开发、考卷落地、200 行红线校验与 `fullstack-rag-v3.zip` 打包交付） | 005-全链路 Trace 诊断与会话历史、知识库分页懒加载及图谱完整法条正文 |
| `006-multi-turn-chat-threads-and-rich-citations.md` | Done（已完成开发、全量测试与构建验证，合入 `master`） | 006-multi-turn-chat-threads-and-rich-citations |
| `007-rag-adjacency-window-and-case-slots.md` | Done（已完成后端实现、`TC-01 ~ TC-05` 考卷落地、`rag_service.py <= 185` 行校验与全量回归） | 007-rag-adjacency-window-and-case-slots |
| `008-sse-streaming-and-context-evals.md` | Done（已完成 SSE 流式接口、前端流式消费、忠实度校验、`TC-01 ~ TC-04` 考卷落地与全量回归） | 008-sse-streaming-and-context-evals |
| `009-agentic-ui-controls-and-faithfulness-evals.md` | Done（已完成前后端开发、考卷落地、`81 passed` 全量回归与全站 UI 实操验证） | 009-agentic-ui-controls-and-faithfulness-evals |
| `010-labor-compensation-calculator.md` | Done（已完成前后端实现、`TC-01 ~ TC-06` 考卷落地、`verify.py` 全量回归与合入 `master`） | 010-labor-compensation-calculator |
| `012a-chat-threads-schema-and-repo.md` | Done（5 轮 0 返工完成开发、`verify.py` 全绿、Review Approved 并合入 master） | 012a-chat-threads-schema-and-repo |
| `012b-chat-threads-api.md` | Done（4 轮 0 返工完成开发、`verify.py` 全绿、Review Approved 并合入 master） | 012b-chat-threads-api |
| `012c-chat-threads-frontend-sync.md` | Approved（`012b` 已合入 `master`，允许 ZCode 立即施工） | 012c-chat-threads-frontend-sync |
| `013a-ima-case-cards-and-synthesis.md` | Approved（`013` 竖切第 1 单：后端结构化案例/法条卡片提取 + `synthesis` 全景归纳流式生成，与 `012c`/`014a` 零文件重叠，允许 ZCode 立即施工） | 013a-ima-case-cards-and-synthesis |
| `013b-ima-case-cards-ui.md` | Draft（待 `013a` 与 `012c` 合入 `master` 后改为 `Approved` 施工） | 013b-ima-case-cards-ui |
| `014a-group-isolation-schema-and-repo.md` | Approved（`014` 竖切第 1 单：库表分组字段 + Repo 可见性过滤，与 `012c` 零文件重叠，允许 ZCode 立即施工） | 014a-group-isolation-schema-and-repo |
| `014b-group-isolation-api-wiring.md` | Draft（待 `014a` 合入 `master` 后改为 `Approved` 施工） | 014b-group-isolation-api-wiring |
| `fix-001-qa-timeline-and-ttft.md` | Done（已完成开发、90 passed 回归、Review Approved 并合入 master） | fix-001-qa-timeline-and-ttft |
| `fix-002-thread-order-and-citation-jump.md` | Done（4 轮 0 返工完成开发、`verify.py` 全绿、Review Approved 并合入 master） | fix-002-thread-order-and-citation-jump |
| `fix-003-law-graph-exact-match-and-ui-width.md` | Done（2 轮熔断交回 Gemini 补全边界正则后通过，`verify.py` 全绿并合入 master） | fix-003-law-graph-exact-match-and-ui-width |
