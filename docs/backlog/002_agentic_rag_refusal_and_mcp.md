# 002-Agentic RAG：多轮指代改写、低分拒答护栏与自动 MCP 兜底

- **状态**：Done（已施工、Review Approved 并收口）
- **提出日期**：2026-12-01
- **责任分工**：规约 / 考卷 / Code Review / 合入 = Gemini ｜ 编码 / 单测 / 跑测 / `pack_review.py` 交付 = ZCode

---

## 1. 目标与背景（Why）
当前 `fullstack-rag` 为单轮固定检索管线，存在三个核心短板：
1. 用户连续追问含指代词（如“那双倍工资怎么算？”、“它有上限吗？”）时，直接拿短句检索容易漏召回；
2. 本地 4 路检索命中极低时，仍会把不相关片段塞给 LLM 硬答，容易编造法条；
3. 北大法宝 MCP 目前仅靠人工勾选 `enable_pkulaw` 静态触发，无法在本地库查不到时自动兜底补查。

本单在不破坏现有接口与 41 个旧测试的前提下，将检索管线升级为具备**指代改写 + 低分拒答 + 自动 MCP 兜底**的 Agentic RAG。

---

## 2. 契约与数据结构（Contract — ZCode 必须逐字对齐并同步更新 `docs/API_SPEC.md`）

### 2.1 `backend/src/schemas/rag.py` 字段扩展（全部向后兼容）
- `AskRequest` 新增 3 个可选字段：
  - `history: list[dict[str, str]] = Field(default_factory=list)`（多轮历史，最多取最近 6 条 `{role, content}`）
  - `min_score: float = Field(default=0.0, ge=0.0, le=1.0)`（低分拒答阈值；**默认 `0.0` 确保旧调用方与旧测试零破坏**）
  - `auto_mcp_fallback: bool = Field(default=False)`（触发低分且未显式开 `enable_pkulaw` 时，是否自动调用北大法宝 MCP 补查）
- `RetrieveResponse` 新增 3 个字段（`AskResponse` 自动继承）：
  - `rewritten_query: str | None = None`（发生改写时的独立检索词；未改写为 `None`）
  - `refused: bool = False`（是否触发低分拒答护栏）
  - `mcp_fallback_triggered: bool = False`（是否由低分自动触发了北大法宝 MCP 补查）

### 2.2 核心逻辑拆至独立模块 `backend/src/services/rag_agent_helpers.py`（严防 `rag_service.py` 超 200 行）
1. **`rewrite_query(question, history, http_client) -> tuple[str, bool]`**：
   - 若 `history` 为空，原样返回 `(question, False)`。
   - 若配置了真实 `llm_api_key`（且非 `"your_api_key"`）且 `llm_mode == "llm"`，调用对话模型改写为独立检索句（超时/异常时安全回落原句）。
   - 未配置真实 Key 或 `retrieve_only` 模式下走确定性规则降级：当 `question` 包含指代词（`"它"`、`"这"`、`"那"`、`"该"`、`"上述"`、`"前面"`、`"这个"`、`"那个"`）且 `history` 存在 `role == "user"` 的历史句时，拼接最近一条用户问题为 `f"{last_user} {question}"` 并返回 `(rewritten, True)`。
   - 发生改写时，在 `retrieve()` 中记录 `TraceStep(step="0_query_rewrite", ...)` 并用改写词执行后续 4 路检索。
2. **`compute_max_relevance(sources: list[SourceChunk]) -> float` 与 `should_refuse(sources, min_score) -> tuple[bool, float]`**：
   - **重要数学约定**：由于 RRF 融合分数量级为 `1/(60+rank) ≈ 0.016`，严禁直接拿 RRF 分数去和 `min_score`（如 `0.3~0.6`）比较。
   - 计算规则：若 `sources` 为空，相关性为 `0.0`；否则优先取所有 `vector_score is not None` 中的最大值；若全为 `None`（纯 BM25 模式），回落取 `score` 最大值。
   - 当 `min_score > 0` 且 `max_rel < min_score` 时判定触发低分（`below_threshold = True`）。
3. **低分拒答与自动 MCP 兜底编排（在 `rag_service.py` 调用 helper）**：
   - 触发低分（`below_threshold == True`）时：
     - 若 `payload.auto_mcp_fallback` 为 `True` 且 `payload.enable_pkulaw` 为 `False`：自动调用 `self._pkulaw.search_laws(effective_query, payload.top_k, payload.pkulaw_token)`，将命中填入 `pkulaw_sources`，置 `mcp_fallback_triggered = True`，记录 `TraceStep(step="5_pkulaw_mcp_fallback", ...)`。
     - 若最终仍触发拒答（本地低分且未通过 MCP 补查拿到有效条目）：`refused = True`，在 `ask()` 中**禁止调用回答 LLM**，直接返回以 `"未在本地知识库中检索到足够相关的法条或案例"` 开头的拒答文案（若 MCP 补查命中了条目，则 `refused = False`，在 `ask()` 中返回注明“本地知识库相关性低于阈值，已自动触发北大法宝 MCP 补查”的整理结果）。

---

## 3. 改动范围与红线（Scope & Non-Goals）

- **允许新增的文件**：
  - `backend/src/services/rag_agent_helpers.py`（须 `<= 200` 行）
  - `backend/tests/test_agentic_002.py`（本单不可篡改考卷）
- **允许修改的文件**：
  - `backend/src/schemas/rag.py`（须 `<= 200` 行）
  - `backend/src/services/rag_service.py`（须 `<= 200` 行）
  - `docs/API_SPEC.md`（同步记录 `/retrieve` 与 `/ask` 新增字段）
  - `docs/CODE_INDEX.md`（仅通过 `python scripts/gen_code_index.py` 自动刷新）
- **严禁触碰的红线**：
  - 严禁修改 `backend/src/api/rag.py`（当前已 194 行，本单无需改动路由层）、`init_db.sql`、`frontend/` 与已有测试文件；
  - 严禁删改旧测试断言；
  - 严禁从项目仓库外读取文件；
  - 严禁执行 `git push` 或合并主分支。

---

## 4. 不可篡改的考卷（Test Spec — ZCode 必须逐条翻译为 `backend/tests/test_agentic_002.py`）

| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） |
| :--- | :--- | :--- | :--- |
| TC-01 | 多轮指代改写 | `history=[{"role":"user","content":"未签劳动合同的赔偿标准"}]`，`question="那双倍工资最多赔几个月？"`（离线规则降级） | `rewritten_query` 非空且同时包含历史主语与当前问题；`traces` 含 `step == "0_query_rewrite"` |
| TC-02 | 低分触发拒答 | `min_score=0.5`，Mock 检索返回最高 `vector_score=0.18`，`auto_mcp_fallback=False` | `refused is True`；回答以 `"未在本地知识库中检索到足够相关的法条或案例"` 开头；**不触发回答 LLM HTTP 请求** |
| TC-03 | 高分放行 & 默认兼容 | ① `min_score=0.5` 且最高 `vector_score=0.72`；② 默认 `min_score=0.0` 且最高 `vector_score=0.05` | 两种情况均 `refused is False`，正常返回 `sources` 与回答 |
| TC-04 | 低分自动 MCP 兜底 | `min_score=0.5`，最高 `vector_score=0.12`，`auto_mcp_fallback=True`，Mock `pkulaw.search_laws` 返回 1 条法条 | `mcp_fallback_triggered is True`、`len(pkulaw_sources) == 1`、`traces` 含 `step == "5_pkulaw_mcp_fallback"`、`refused is False` |
| TC-05 | 参数越界校验 | 构造 `AskRequest(question="测试", min_score=1.5)` 与 `min_score=-0.1` | 抛出 `ValidationError`（对应 FastAPI 422） |
| TC-06 | 200 行红线 & 零回归 | 扫描 `backend/src/**/*.py` 行数并运行 `make test` | 全仓源码均 `<= 200` 行；原有测试零删改且本次新增考卷全绿 |

---

## 5. ZCode 施工交付清单（链路结尾必须全部完成并贴出）
- [ ] `make test` 真实终端输出（清晰显示 `test_agentic_002.py` 全绿）
- [ ] `wc -l backend/src/schemas/rag.py backend/src/services/rag_service.py backend/src/services/rag_agent_helpers.py` 真实输出（均 `<= 200` 行）
- [ ] 已更新 `docs/API_SPEC.md` 并运行 `python scripts/gen_code_index.py` 刷新 `docs/CODE_INDEX.md`
- [ ] **已执行 `python pack_review.py` 生成轻量审稿 `.zip` 包，并贴出完整路径与大小**
- [ ] `git diff --stat`（确认无越界文件）
- [ ] **确认未执行 `git push` 或合并主分支**

---

## 6. Gemini Code Review 与提交记录（由 Gemini 填写）
- **Review 结论**：Approved（首轮 Changes Requested 的 2 处 llm 模式漏传已修复并加测 `test_tc04b_llm_fallback_body_contains_rewrite_and_mcp_text`，复审放行）
- **核查项**：考卷覆盖 / 越界检查 / 200 行红线 / 数学逻辑（非 RRF 分数误判）/ 文档同步
- **标准 Commit Message**：`feat(rag): add query rewrite, low-score refusal guardrail, and auto PKULaw MCP fallback (002)`
