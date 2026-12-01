# 007-rag-adjacency-window-and-case-slots

- **状态**：Done（已完成后端实现、`TC-01 ~ TC-05` 考卷落地、`rag_service.py <= 185` 行校验与全量回归）
- **提出日期**：2026-12-01
- **责任分工**：规约 / 考卷 / Code Review / 合入 = Gemini ｜ 编码 / 单测 / 跑测 / `pack_review.py` 交付 = ZCode

## 1. 目标与背景（Why）
1. **切块边界截断（Lost-in-Chunk）**：512 字切片常把法条的“但书/例外条款”或判决书“本院认为”的上下文切到相邻块中，仅把单块送入大模型容易断章取义。
2. **多轮追问事实丢失**：多轮对话中用户分步补充工龄、月薪、解除原因等事实，仅靠简单拼接上一句改写会丢失前面累积的关键案情要素。

## 2. 契约与架构设计（Contract — ZCode 必须逐字对齐并同步 `docs/API_SPEC.md`）
- **仓储层相邻切片批量读取（修改 `backend/src/repositories/rag_search_repo.py`，`<= 200` 行）**：
  - 新增 `fetch_adjacent_chunks(self, pairs: list[tuple[UUID, int]]) -> dict[tuple[UUID, int], str]`，单条 SQL 批量查询 `chunk_index - 1` 与 `chunk_index + 1` 的相邻切片文本。
- **上下文扩窗与案情槽位服务（新增 `backend/src/services/rag_context_builder.py`，`<= 200` 行）**：
  - `expand_sources_window(repo, sources, enable_window)`：拼接前后相邻切片（前块末尾 220 字 + 当前块 + 后块开头 220 字，同文档去重），写入 `SourceChunk.context_text`；
  - `extract_case_slots(question, history)`：提取多轮累积的 `tenure`（工龄）、`salary`（月薪）、`termination_reason`（解除原因）、`evidence`（证据状态），拼装为 `[已确认案情背景]` 前缀注入 `generate_answer`。
- **Schema 与编排接入（修改 `schemas/rag.py`、`services/rag_service.py`、`services/rag_agent_helpers.py`）**：
  - `AskRequest` 新增 `enable_context_window: bool = False`；`SourceChunk` 新增 `context_text: str | None = None`；`RetrieveResponse` 新增 `case_slots: dict[str, str] = Field(default_factory=dict)`；
  - `RagService.retrieve()` 追加 `step="4.2_context_window"` Trace。

## 3. 改动范围与红线（Scope & Non-Goals）
- **允许新增**：`backend/src/services/rag_context_builder.py`、`backend/tests/test_007_context_window_and_slots.py`
- **允许修改**：`backend/src/repositories/rag_search_repo.py`、`backend/src/schemas/rag.py`、`backend/src/services/rag_service.py`（严格 `<= 185` 行）、`backend/src/services/rag_agent_helpers.py`、相关前端文件及 `docs/`
- **严禁触碰的红线**：严禁修改 `init_db.sql`；`rag_service.py <= 185` 行，其余所有源码文件严格 `<= 200` 行。

## 4. 不可篡改的考卷（Test Spec — 落入 `backend/tests/test_007_context_window_and_slots.py`）
| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） |
| :--- | :--- | :--- | :--- |
| TC-01 | 相邻切片扩窗拼接 | 命中 `chunk_index=5`，Mock 返回 `index=4` 与 `index=6` | `sources[0].context_text` 同时包含前块、当前块与后块文本，原 `content` 不变 |
| TC-02 | 首尾边界安全扩窗 | 命中首块 `chunk_index=0` 且无 `index=-1` | 不报错、不查负数索引，仅拼接后块 `index=1` |
| TC-03 | 多轮案情槽位累积 | `history` 含“干了3年”，追问“月薪8000违法辞退赔多少” | `res.case_slots` 提取出 `tenure` 与 `salary`，送入 LLM 的 Prompt 含 `[已确认案情背景]` |
| TC-04 | 真实 PG 批量扩窗查询 | 在 `rag_db_test` 插入 3 个连续切片并调用 `fetch_adjacent_chunks` | 单次查询准确返回前后相邻切片字典 |
| TC-05 | 200 行红线 & 回归全绿 | 扫描全仓源码行数并运行 `make test` | `rag_service.py <= 185` 行，全仓其余文件 `<= 200` 行，全量测试通过 |
