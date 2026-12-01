# 009-agentic-ui-controls-and-faithfulness-evals

- **状态**：Done（已完成前后端开发、考卷落地、`81 passed` 全量回归与全站 UI 实操验证）
- **提出日期**：2026-12-01
- **责任分工**：规约 / 考卷 / Code Review / 合入 = Gemini ｜ 编码 / 单测 / 跑测 / `pack_review.py` 交付 = ZCode

## 1. 目标与背景（Why）
1. **后端能力未透出到前端**：002 的低分拒答阈值（`min_score`）与自动 MCP 兜底（`auto_mcp_fallback`）、007 的相邻切片扩窗（`enable_context_window`）与案情槽位记忆（`case_slots`）已在后端实现，但 `RagWorkspaceView.vue` 与 `RetrievalComparePanel.vue` 尚未提供开关控制与可视化反馈。
2. **评测门禁未串联忠实度与多轮落库**：008 已实现 `EvalService.check_faithfulness()` 与 `EvalCaseCreate.context_history`，但数据库表 `rag_eval_cases` 尚无持久化列，`run_all()` 与前端 `EvalManager.vue` 也未展示忠实度结果。

## 2. 契约与数据结构（Contract — 同步更新 `docs/API_SPEC.md`）

### 2.1 数据库幂等迁移（允许修改 `backend/scripts/init_db.sql`）
在 `rag_eval_cases` 表及幂等 `ALTER TABLE` 中新增 3 列：
- `context_history JSONB NOT NULL DEFAULT '[]'::jsonb`
- `last_faithful BOOLEAN`
- `last_faithfulness_detail JSONB NOT NULL DEFAULT '{}'::jsonb`

### 2.2 后端接口与 Schema 变更（`backend/src/schemas/rag.py`、`api/eval.py`、`services/eval_service.py`、`repositories/eval_repo.py`）
- `EvalCaseUpdate` 新增：`context_history: list[dict[str, str]] = Field(default_factory=list)`
- `EvalCaseOut` 新增：
  - `context_history: list[dict[str, str]] = Field(default_factory=list)`
  - `last_faithful: bool | None = None`
  - `last_faithfulness_detail: dict[str, Any] = Field(default_factory=dict)`
- `POST /api/v1/rag/eval/run` 新增可选查询参数：`with_faithfulness: bool = Query(default=False)`
  - 为 `false` 时（默认，向后兼容）：仅执行 `retrieve()` 校验命中率；
  - 为 `true` 时：对每条用例执行 `ask()` 并调用 `EvalService.check_faithfulness(ans.answer, ans.sources)`，写回 `last_faithful` 与 `last_faithfulness_detail`，返回体额外包含 `faithful_count: int` 与 `faithfulness_rate: float`。

### 2.3 前端工作台与评测界面闭环（`frontend/src/`）
- `frontend/src/api/ragClient.ts`：
  - `SourceChunk` 补齐 `context_text?: string | null`；
  - `RetrieveResponse` 补齐 `case_slots?: Record<string, string>`；
  - `EvalCase` 补齐 `context_history`、`last_faithful`、`last_faithfulness_detail`；
  - `runEvalSuite(token, searchMode, topK, withFaithfulness = false)` 透传 `with_faithfulness`。
- `frontend/src/views/RagWorkspaceView.vue`（严格 `<= 200` 行）：
  - 工具栏增加：`相邻扩窗`（`enableContextWindow`，默认 `false`）、`低分阈值`（`minScore`，0~1 默认 `0`）、`MCP 兜底`（`autoMcpFallback`，默认 `false`），并透传给 `/retrieve` 与 `/ask/stream`；
  - 展示当前线程最近一次返回的 `case_slots` 标签（`工龄` / `月薪` / `解除/争议原因` / `证据状态`）。
- `frontend/src/components/RetrievalComparePanel.vue`（严格 `<= 200` 行）：
  - 当 `s.context_text` 存在且长于 `s.content` 时，支持折叠展开「查看扩窗前后文」。
- `frontend/src/components/EvalManager.vue`（严格 `<= 200` 行）：
  - 增加「校验忠实度」勾选框（调用 `with_faithfulness=true`）；
  - 新增/编辑表单支持可选多轮前置上下文（每行一条或 JSON 数组），卡片展示 `last_faithful` 徽章与幻觉法条/越界角标提示。

## 3. 改动范围与红线（Scope & Non-Goals）
- **允许新增**：`backend/tests/test_009_agentic_ui_and_evals.py`（必要时可拆小型前端 composable/helper，保持 `<= 200` 行）
- **允许修改**：
  - `backend/scripts/init_db.sql`
  - `backend/src/repositories/eval_repo.py`、`backend/src/schemas/rag.py`、`backend/src/api/eval.py`、`backend/src/services/eval_service.py`
  - `frontend/src/api/ragClient.ts`、`frontend/src/views/RagWorkspaceView.vue`、`frontend/src/components/RetrievalComparePanel.vue`、`frontend/src/components/EvalManager.vue`
  - `docs/API_SPEC.md`、`docs/PRD.md`、`docs/CODE_INDEX.md`
- **严禁触碰的红线**：
  - 不修改 `rag_service.py`、`rag_stream_service.py` 与 `rag_context_builder.py` 的既有检索/流式契约；
  - 全仓所有源码文件严格 `<= 200` 行（`rag_service.py <= 185` 行）。

## 4. 不可篡改的考卷（Test Spec — 落入 `backend/tests/test_009_agentic_ui_and_evals.py`）
| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） |
| :--- | :--- | :--- | :--- |
| TC-01 | 多轮用例入库与回放 | 在 `rag_db_test` 创建含 `context_history` 的用例并执行 `POST /rag/eval/run` | `EvalRepo` 准确持久化并返回 `context_history`，`run_all` 将其传入 `AskRequest.history` |
| TC-02 | 批量忠实度评测落库 | `POST /rag/eval/run?with_faithfulness=true`（Mock `ask()` 返回含 `[9]` 或幻觉法条） | 响应包含 `faithful_count` 与 `faithfulness_rate`，DB 写回 `last_faithful=False` 及 `last_faithfulness_detail` |
| TC-03 | 权限边界校验 | `readonly` 角色调用 `POST/PUT /rag/eval/cases` 携带 `context_history` | 返回 `403 Forbidden`，数据库无脏写入 |
| TC-04 | 前端类型与控件透传 | 检查前端类型与构建（`pnpm type-check && pnpm build`） | 0 error；`ragClient.ts`、`RagWorkspaceView.vue`、`EvalManager.vue` 包含对应字段透传且均 `<= 200` 行 |
| TC-05 | 回归与行数门禁 | 运行全量 `make test` 与源码行数扫描 | 全部历史测试（001~008）+ 009 测试全绿，全仓源码文件 `<= 200` 行 |

## 5. ZCode 施工交付清单（链路结尾必须全部完成并贴出）
- [ ] `make test` 真实终端输出（显示 TC-01 ~ TC-05 及全部历史用例通过）
- [ ] `pnpm type-check && pnpm build` 通过输出
- [ ] 已执行 `python scripts/gen_code_index.py`
- [ ] **已执行 `python pack_review.py` 生成轻量审稿 `.zip` 包，并贴出完整路径与大小**
- [ ] `git diff --stat`（确认无越界文件）
- [ ] **确认未执行 `git push` 或合并主分支**

## 6. Gemini Code Review 与提交记录（由 Gemini 填写）
- **Review 结论**：Pending
- **核查项**：考卷覆盖 / 越界检查 / 200 行红线 / 安全边界 / 文档同步
- **标准 Commit Message**：`feat(eval,ui): wire 002/007 controls, case slots, and faithfulness evals (009)`
