# fix-001-qa-timeline-and-ttft

- **状态**：Done（已完成开发、90 passed 回归、Review Approved 并合入 master）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode / DeepSeek Flash

## 1. 现象与根因
提问页面慢时无法定位瓶颈：
1. `rag_service.py` 中 `0_query_rewrite` 的 `elapsed_ms` 硬编码为 `0`，触发大模型改写时真实耗时未记入 Trace；
2. `rag_stream_service.py` 未记录首字延迟（TTFT：调用 LLM 到收到第一个非空 `delta` 的耗时），分不清是首字慢还是生成慢；
3. 前端 `ChatThreadPanel.vue` 默认折叠 Trace，缺少直观的时间线展示。

## 2. 精确契约与修改指南（严守 `rag_service.py <= 185`，其余 `<= 200`）
- **`backend/src/services/rag_service.py`（当前 183 行，禁止超 185 行）**：
  - 在调用 `rewrite_query(...)` 前后用 `time.perf_counter()` 计时，将真实毫秒数 `rewrite_ms` 写入 `TraceStep(step="0_query_rewrite", ..., elapsed_ms=rewrite_ms)`。
- **`backend/src/services/rag_stream_service.py`（当前 117 行）**：
  - 流式循环中记录 `ttft_ms: int | None = None`：收到首个非空 `delta` 时记录 `ttft_ms = int((time.perf_counter() - t0) * 1000)`；
  - `done` 事件除 `elapsed_ms`、`trace` 外，补充 `"ttft_ms": ttft_ms, "gen_ms": gen_ms`，并在 `6_llm_generate` 的 `detail` 中写入 `"ttft_ms": ttft_ms`。
- **`frontend/src/api/ragStreamClient.ts`**：
  - `StreamAskHandlers.onDone` 参数扩展为 `{ elapsed_ms: number; ttft_ms?: number | null; gen_ms?: number; trace?: TraceStep }`。
- **`frontend/src/composables/useChatHistory.ts` & `RagWorkspaceView.vue` & `ChatThreadPanel.vue`**：
  - `ChatRecord` 新增可选 `ttftMs?: number | null`；
  - `RagWorkspaceView.vue` 的 `onDone` 将 `ttft_ms` 写入 `m.ttftMs`；
  - `ChatThreadPanel.vue` 在助手气泡内（回答上方或 Trace 按钮旁）展示紧凑时间线：从 `msg.traces` 提取关键步骤耗时（如 `改写 Xms · 检索 Yms · 首字 Zms · 总计 Wms`）。

## 3. 允许修改文件与红线
- **允许新增**：`backend/tests/test_fix_001_timeline_ttft.py`
- **允许修改**：`backend/src/services/rag_service.py`、`backend/src/services/rag_stream_service.py`、`frontend/src/api/ragStreamClient.ts`、`frontend/src/composables/useChatHistory.ts`、`frontend/src/views/RagWorkspaceView.vue`、`frontend/src/components/ChatThreadPanel.vue`、`docs/PRD.md`、`docs/CODE_INDEX.md`
- **严禁触碰**：不修改 `init_db.sql`、`api/rag.py`、不改变 `/ask/stream` SSE 事件名；`rag_service.py <= 185` 行。

## 4. 不可篡改考卷（`backend/tests/test_fix_001_timeline_ttft.py`）
| 用例 | 场景 | 预期结果 |
| :--- | :--- | :--- |
| TC-01 | 改写真实耗时 | `rewrite_query` 耗时 20ms 时，`0_query_rewrite` 的 `elapsed_ms >= 15`（非硬编码 0） |
| TC-02 | 流式 TTFT 上报 | Mock `/ask/stream` 推送 2 个 `delta`，`done` 帧包含 `ttft_ms`（`int >= 0`）与 `gen_ms`，且 `trace.detail["ttft_ms"] == done["ttft_ms"]` |
| TC-03 | 回归与红线 | 运行 `python scripts/verify.py` 全部通过，`rag_service.py <= 185` 行 |
