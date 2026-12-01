# 003-跨平台中文 BM25 加固与可选 Rerank 精排层

- **状态**：Done（已施工、Review Approved 并合入 master）
- **提出日期**：2026-12-01
- **责任分工**：规约 / 考卷 / Code Review / 合入 = Gemini ｜ 编码 / 单测 / 跑测 / `pack_review.py` 交付 = ZCode

---

## 1. 目标与背景（Why）
1. **消除跨平台中文 FTS 陷阱**：在 macOS `Postgres.app` PG17 等环境中，系统 `libc` locale 会将汉字归类为 `blank` token，导致 `to_tsvector('simple', 中文)` 产空、中文 BM25 必然 0 命中。需要让中文 BM25 索引与查询彻底免疫操作系统 locale 差异。
2. **补齐 Rerank 精排层**：四路 RRF 融合目前仅依赖各路排名倒数，缺少对 Query-Chunk 语义相关性的二次精排，引入可选的独立 Rerank 模块并支持本地离线降级，配合 `eval` 量化验证效果。

---

## 2. 契约与方案要点（Contract — 放行前随 `002` 基线二次确认）

### 2.1 跨平台中文 BM25 免疫方案（`backend/src/infra/tokenizer.py` & `rag_search_repo.py`）
- **方案**：在 `tokenizer.py` 提供 `encode_bm25_tokens(text: str) -> str`（将中文词元稳定映射为纯 ASCII token，例如 `uXXXX` 或短哈希前缀，英文/数字保持原样），入库写 `tsv` 与查询拼 `tsquery` 均通过同一编码函数——由于全部是 ASCII 词元，PostgreSQL `simple` 配置在 **macOS / Windows / Linux 任意 locale 下 100% 一致命中**，且无需额外数据库扩展或改表结构！
- **兼容与平滑迁移**：提供独立重建 `rag_chunks.tsv` 的小脚本（或在 `migrate.py` 补充幂等回填命令），并同步 `test_unit_core.py` / `test_repo_db.py` 验证 macOS PG17 彻底全绿。

### 2.2 可选 Rerank 精排层（新增 `backend/src/services/rerank_service.py`，`<= 200` 行）
- `AskRequest` 新增可选字段：`enable_rerank: bool = Field(default=False)`（默认关闭，保持旧行为零破坏）。
- `RerankService.rerank(query, candidates, top_k)`：
  - 若配置了 `RERANK_BASE_URL` / `RERANK_MODEL`，调用兼容 `/rerank` 接口重排候选切片；
  - 未配置或接口异常时安全降级为本地词面+法条锚点重合度重排，并记录 `TraceStep(step="4.5_rerank", ...)`（标注 `provider` 与耗时）。
- 在 `rag_service.py` 中位于 `4_fusion` 之后（若 `enable_rerank=True`，融合阶段先保留 `max(top_k * 2, 10)` 条候选喂给 Rerank，再截断至 `top_k` 并保持法条保底配额）。

---

## 3. 改动范围与红线（Scope & Non-Goals）
- **允许新增**：`backend/src/services/rerank_service.py`、`backend/tests/test_bm25_rerank_003.py`
- **允许修改**：`backend/src/infra/tokenizer.py`、`backend/src/repositories/rag_repo.py`、`backend/src/repositories/rag_search_repo.py`、`backend/src/schemas/rag.py`、`backend/src/services/rag_service.py`、`backend/src/config.py`、`docs/API_SPEC.md`、`docs/CODE_INDEX.md`
- **严禁触碰**：不引入重型第三方 Python Rerank 模型权重依赖（保持 HTTP 接口 + 轻量化降级）；所有文件 `<= 200` 行；不执行 `git push`。

---

## 4. 不可篡改的考卷（Test Spec — 放行后落入 `backend/tests/test_bm25_rerank_003.py`）

| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） |
| :--- | :--- | :--- | :--- |
| TC-01 | ASCII 编码跨平台性 | 对含中英文混合法条文本调用 `encode_bm25_tokens` | 输出全部为纯 ASCII 字符，中英关键词均可确定性往返匹配 |
| TC-02 | 中文 BM25 跨平台命中 | 在当前 PostgreSQL 库写入中文切片并用中文关键词调用 `search_bm25` | 无论 macOS/Windows，均稳定命中且 `score > 0` |
| TC-03 | Rerank 精排生效 | 构造 4 条候选切片，`enable_rerank=True`（离线降级或 Mock `/rerank`） | 返回排序按精排分数重排，`traces` 含 `step == "4.5_rerank"` |
| TC-04 | Rerank 异常降级 | Mock `/rerank` 返回 500 或超时 | 不抛 500，自动降级为本地排序并在 Trace `detail` 记录降级告警 |
| TC-05 | 200 行红线 & 全量零回归 | 运行全量 `make test` 与 200 行扫描 | 全仓 `backend/src/**/*.py <= 200` 行，全部测试 0 failed |

---

## 5. ZCode 施工交付清单（放行后执行）
- [ ] `make test` 完整终端输出（含 macOS/Windows 中文 BM25 全部全绿）
- [ ] `wc -l` 确认改动文件均 `<= 200` 行
- [ ] 已更新 `docs/API_SPEC.md` 并运行 `python scripts/gen_code_index.py`
- [ ] 已执行 `python pack_review.py` 生成轻量审稿 `.zip` 包并贴出路径与大小
- [ ] `git diff --stat` 且未执行 `git push`

---

## 6. Gemini Code Review 与提交记录（由 Gemini 填写）
- **Review 结论**：Approved（首轮一次性放行；认可为满足 `rag_service.py ≤185 行` 而将 002 的 guard/MCP 编排下沉至 `rag_agent_helpers.resolve_guard_and_pkulaw` 的范围处理）
- **核查项**：考卷覆盖（TC-01~05）/ 越界检查 / 200 行红线（rag_service=185）/ 跨平台 BM25 同源编码 / Rerank 异常降级 / 文档同步
- **标准 Commit Message**：`feat(rag): cross-platform ASCII-encoded BM25 and optional rerank layer (003)`
- **合入方式**：`git merge --no-ff feature/bm25-rerank-003`（含 002 提交一并进入 master），合入后 `make test` 53 passed
