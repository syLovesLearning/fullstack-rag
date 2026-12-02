# PITFALLS.md — 工程避坑账本与隐性不变量（Agent 必读）

> 本文件只记录**不在接口契约中体现、但改动极易踩雷**的历史真坑。新踩的坑修复后在此追加 1~2 行，全文严控在 80 行以内。

## 1. 前端与流式交互（Vue 3 + TypeScript）
- **流式状态必须修改响应式 Proxy**：`useChatHistory.ts` 中的 `threads` 是 `ref<ChatThread[]>`。流式 `onDelta` 更新气泡时**严禁直接修改未代理的原始对象**，必须调用 `patchRecord(id, fn)` 修改 `threads.value` 内的响应式代理，否则 DOM 不会实时重绘（见 `008` 修订 `07040da`）。
- **富文本安全顺序不可颠倒**：`utils/richCitation.ts` 必须**先执行 `escapeHtml()` 全量转义**，再替换标题、列表、加粗与 `.cite-pill` 角标；严禁引入未消毒 HTML 或重型第三方富文本库。
- **`import.meta.env` 类型安全**：`client.ts` 读取 `BASE_URL` 需保留类型收窄（避免 `vue-tsc --noEmit` 在不同 TS 配置下报 `Property 'env' does not exist on type 'ImportMeta'`）。

## 2. 后端检索、法规识别与 PostgreSQL
- **跨平台中文 BM25 编码不可绕过**：macOS 上的 PostgreSQL 17 `simple` 配置会将 UTF-8 汉字识别为 blank 导致中文 `tsquery` 0 命中。所有入库 `tsv` 与查询 `tsquery` **必须统一经 `infra/tokenizer.py:encode_bm25_tokens` 转为纯 ASCII 词元**（见 `003`）。
- **`is_law_doc()` 案例排除优先级**：裁判案例文件名可能包含“法”字（如 `案例二_未入库法规.md`）。`infra/law_linker.py:is_law_doc()` **必须优先排除 `("(", "（", "案例")` 开头或 `[案例:` 内容**，再匹配法条关键词，否则案例会被误过滤出图谱与案例通道（见 `005` TC-02）。
- **低分拒答判定基准**：`should_refuse()` 必须按最高 `vector_score`（余弦相似度 0~1）判定，**严禁拿 RRF 融合分（约 0.01~0.03）与 `min_score` 比较**（见 `002`）。
- **SSE 反向代理禁缓冲**：`/api/v1/rag/ask/stream` 的 `StreamingResponse` 必须保留 `Cache-Control: no-cache` 与 `X-Accel-Buffering: no` 响应头，防止 Vite Proxy 或 Nginx 攒包导致前端看似非流式。
- **向后兼容 Fake Repo**：测试集中存在历史轻量 `_Fake*Repo` 替身；在路由层为已有 Repo 方法新增可选参数时，若参数为空默认值建议按需透传或提供缺省兼容（见 `api/eval.py:create_eval_case`）。

## 3. 跨平台命令、测试隔离与行数红线
- **Windows 命令陷阱**：Windows PowerShell 默认策略可能拦截 `pnpm.ps1`，且虚拟环境位于 `backend/.venv/Scripts/python.exe`（而非 `.venv/bin/python`）。**验证统一运行 `python scripts/verify.py`**，切勿硬编码 Unix 路径。
- **并行测试库隔离**：新增 PG 集成测试请优先复用 `backend/tests/conftest.py` 的 `test_pg_dsn` fixture（支持 `TEST_PG_DB` 环境变量分库），避免多 Agent 并行 `TRUNCATE` 冲突。
- **单文件行数高压线**：`backend/src/services/rag_service.py <= 185` 行，其余全仓前后端源码严格 `<= 200` 行。修改 `verify.py` 预警名单中的高密度文件（余量 `<= 15` 行）前，**必须先拆分子模块/子组件**，严禁靠删注释硬塞。
