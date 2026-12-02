# 008-sse-streaming-and-context-evals

- **状态**：Done（已完成 SSE 流式接口、前端流式消费、忠实度校验、`TC-01 ~ TC-04` 考卷落地与全量回归）
- **提出日期**：2026-12-01
- **责任分工**：规约 / 考卷 / Code Review / 合入 = Gemini ｜ 编码 / 单测 / 跑测 / `pack_review.py` 交付 = ZCode

## 1. 目标与背景（Why）
1. **消除回答等待白屏**：提供 SSE 流式接口，先秒推检索 Trace 与命中片段，再逐字流式推送大模型生成内容。
2. **上下文优化效果量化门禁**：在评测服务中新增多轮上下文历史支持与确定性法条/角标忠实度校验，防止法条幻觉。

## 2. 契约与架构设计（Contract — ZCode 必须逐字对齐并同步 `docs/API_SPEC.md`）
- **SSE 流式问答接口（新增 `backend/src/services/rag_stream_service.py`，并在 `backend/src/api/rag.py` 挂载，均 `<= 200` 行）**：
  - 路由：`POST /api/v1/rag/ask/stream`（鉴权 `get_current_auth`，请求体 `AskRequest`，响应 `text/event-stream`）；
  - SSE 事件帧：`event: retrieval`（推送 `RetrieveResponse`）→ `event: delta`（推送增量 `{"content": "..."}`）→ `event: done`（推送 `{"elapsed_ms": int, "trace": TraceStep}`）→ 异常时 `event: error`。
- **多轮与忠实度 Evals 扩展（修改 `backend/src/services/eval_service.py` & `backend/src/schemas/rag.py`，均 `<= 200` 行）**：
  - `EvalCaseCreate` 新增可选 `context_history: list[dict[str, str]] = Field(default_factory=list)`；
  - `EvalService.check_faithfulness(answer, sources)` 校验回答中引用的 `[n]` 角标是否越界、提及的实体法条号是否均存在于命中片段中。
- **前端 SSE 流式消费（新增 `frontend/src/api/ragStreamClient.ts`，修改 `RagWorkspaceView.vue`，均 `<= 200` 行）**：
  - 点击「RAG 问答」优先走 `streamAskQuestion()`，实现检索秒出 + 回答逐字打字机流式渲染。

## 3. 改动范围与红线（Scope & Non-Goals）
- **允许新增**：`backend/src/services/rag_stream_service.py`、`frontend/src/api/ragStreamClient.ts`、`backend/tests/test_008_stream_and_faithfulness.py`
- **允许修改**：`backend/src/api/rag.py`、`backend/src/services/eval_service.py`、`backend/src/schemas/rag.py`、`frontend/src/views/RagWorkspaceView.vue`、`docs/API_SPEC.md`、`docs/CODE_INDEX.md`、`docs/PRD.md`
- **严禁触碰的红线**：严禁修改 `init_db.sql`；保留原有 `POST /api/v1/rag/ask` 同步接口 100% 兼容；所有源码文件严格 `<= 200` 行。

## 4. 不可篡改的考卷（Test Spec — 落入 `backend/tests/test_008_stream_and_faithfulness.py`）
| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） |
| :--- | :--- | :--- | :--- |
| TC-01 | SSE 事件帧顺序与内容 | `LLM_MODE=llm` 下请求 `POST /api/v1/rag/ask/stream`（Mock SSE 流） | 依次收到 `retrieval` → 至少 1 个 `delta` → `done`，拼接 `delta` 等于完整回答 |
| TC-02 | 低分拒答流式短路 | 设 `min_score=0.95` 触发低分拒答后调用 `/ask/stream` | 不请求回答 LLM，`retrieval` 帧 `refused=true`，`delta` 帧返回拒答文案 |
| TC-03 | 法条幻觉与角标越界检测 | 回答含未在 `sources` 出现的 `《劳动合同法》第99条` 或越界 `[9]` | `check_faithfulness` 返回 `faithfulness_ok is False` 且检出幻觉引用 |
| TC-04 | 200 行红线 & 全量回归 | 扫描全仓文件行数并运行 `make test` 与 `pnpm build` | 全仓源码文件 `<= 200` 行，前后端构建与全量测试 100% 通过 |

## 5. 后续 Bug Fix 修订（`07040da`）
- **问题现象**：发送问题后气泡未立即上屏；`useChatHistory.addRecord()` 返回未代理原始对象导致 `onDelta` 流式吐字不触发 Vue 实时刷新，且检索返回到首字输出前缺少阶段反馈。
- **修复内容**：`RagWorkspaceView.vue` 发送即乐观上屏并清空输入框；`useChatHistory.ts` 改为返回响应式代理并新增 `patchRecord()`；`ChatThreadPanel.vue` 展示旋转加载态、首包命中提示（`已命中 N 条参考片段…`）与 `流式生成中…` 标记；`api/rag.py` 为 `/ask/stream` 补充 `Cache-Control: no-cache` 与 `X-Accel-Buffering: no`。
