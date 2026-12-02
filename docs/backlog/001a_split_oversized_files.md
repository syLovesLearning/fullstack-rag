# 001A-拆分超 200 行核心模块（纯重构零行为变更）

* **状态**：Done（已完成重构、考卷验证并合入 master）

* **提出日期**：2026-12-01

* **责任分工**：规约 / 考卷 / Code Review / Commit = Gemini ｜ 编码 / 单测实现 / 本地跑测 = ZCode

## 1. 目标与背景（Why）

当前仓库中 `backend/src/repositories/rag_repo.py`（241 行）与 `backend/src/services/rag_service.py`（242 行）已超过 `AGENTS.md` 单文件 `<= 200` 行的工程红线。本单执行纯结构拆分，将两处文件收口到红线以内，同时保持 100% 向后兼容与零行为变更，为后续 Step B（检索智能体化）扫清结构障碍。

## 2. 拆分契约与兼容性要求（Contract — ZCode 必须逐字对齐）

### 2.1 拆分 `backend/src/repositories/rag_repo.py`

1. **新增文件**：`backend/src/repositories/rag_search_repo.py`（须 `<= 200` 行）

   * 迁入 4 个多路检索方法及相关 SQL 常量/辅助函数（`_LAW_FILTER`、`_vec_literal`）：

     * `search_vector`

     * `search_bm25`

     * `search_law_chunks`

     * `search_cases_by_articles`

   * 封装为 `RagSearchMixin`（或其他清晰的 Mixin/基类，依赖 `self._pool`）。

2. **保留并精简**：`backend/src/repositories/rag_repo.py`（须 `<= 200` 行）

   * `RagRepo` 继承 `RagSearchMixin`，仅保留文档与切片 CRUD（`get_document`、`get_by_hash`、`create_document`、`update_case_extract`、`list_documents`、`list_chunks`、`sample_chunks`、`update_status`、`clear_chunks`、`insert_chunks_batch`、`delete_document`）。

   * **兼容红线**：`from src.repositories.rag_repo import RagRepo` 及其全部公开方法名、参数签名、返回值结构必须 100% 保持不变（全仓 9 处调用方无需改动）。

### 2.2 拆分 `backend/src/services/rag_service.py`

1. **新增文件**：`backend/src/services/rag_fusion.py`（须 `<= 200` 行）

   * 迁入纯逻辑函数（不依赖数据库或 HTTP）：

     * `chunk_reference`（原 `_chunk_reference`）

     * `format_citations`（原 `_format_citations`）

     * `fuse_rrf`（原 `RagService._fuse_rrf` 的核心 RRF 四路融合与法条加权逻辑）

2. **保留并精简**：`backend/src/services/rag_service.py`（须 `<= 200` 行）

   * `RagService` 仅保留编排流程（`__init__`、`retrieve`、`_generate_answer`、`ask`），内部调用 `rag_fusion.py` 的纯函数。

   * **兼容红线**：必须在 `rag_service.py` 中保留 `_chunk_reference` 与 `_format_citations` 的导入别名（re-export），确保现有 `backend/tests/test_unit_core.py:9` 无需修改即可通过；`RagService._fuse_rrf` 若有测试或内部调用也保持可调用委托。

## 3. 改动范围与红线（Scope & Non-Goals）

* **允许新增的文件**：

  * `backend/src/repositories/rag_search_repo.py`

  * `backend/src/services/rag_fusion.py`

  * `backend/tests/test_refactor_001a.py`（本单考卷对应的专项单测）

* **允许修改的文件**：

  * `backend/src/repositories/rag_repo.py`

  * `backend/src/services/rag_service.py`

  * `docs/CODE_INDEX.md`（仅允许通过 `python3 scripts/gen_code_index.py` 自动刷新）

* **严禁触碰的红线**：

  * 严禁修改 `backend/src/api/`、`backend/src/schemas/`、`backend/scripts/`、`frontend/` 任何文件；

  * 严禁修改任何 SQL 查询逻辑、RRF 打分权重或法条过滤规则；

  * 严禁修改或删除 `backend/tests/` 下原有的 4 个测试文件（`test_api_routes.py`、`test_api_smoke.py`、`test_repo_db.py`、`test_unit_core.py`）；

  * 严禁执行 `git commit` / `git push`。

## 4. 不可篡改的考卷（Test Spec — ZCode 必须逐条翻译为 `backend/tests/test_refactor_001a.py`）

| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） | 
| ----- | ----- | ----- | ----- | 
| TC-01 | 200 行红线门禁 | 扫描 `backend/src/` 下全部 `.py` 文件的行数 | 所有文件行数均 `<= 200`（特别是 `rag_repo.py`、`rag_search_repo.py`、`rag_service.py`、`rag_fusion.py`） | 
| TC-02 | `RagRepo` 向后兼容 | 导入 `from src.repositories.rag_repo import RagRepo` | `RagRepo` 具备全部 4 个检索方法（`search_vector`、`search_bm25`、`search_law_chunks`、`search_cases_by_articles`）及全部 CRUD 方法 | 
| TC-03 | `rag_service` 导出兼容 | 导入 `from src.services.rag_service import RagService, _chunk_reference, _format_citations` | 导入无报错，`_chunk_reference` 与 `_format_citations` 返回结果与 `rag_fusion` 中函数完全一致 | 
| TC-04 | `fuse_rrf` 纯函数校验 | 构造含向量、BM25、独立法条、法条→案例 4 路模拟行调用 `fuse_rrf` | 正确去重合并、按 RRF 分数降序截断至 `top_k`，且法条通道权重 `law_weight` 生效 | 
| TC-05 | 全量零回归 | 执行 `make test` | 原有 35 个测试 + 新增考卷测试全部 PASS，0 failed、0 error | 

## 5. ZCode 施工交付清单（完工必须贴出）

* \[ \] `git diff --stat`（含新增文件列表，证明未越界改动红线外文件）

* \[ \] `wc -l backend/src/repositories/rag_repo.py backend/src/repositories/rag_search_repo.py backend/src/services/rag_service.py backend/src/services/rag_fusion.py` 真实输出

* \[ \] `make test` 完整终端输出（清晰显示原有测试 + `test_refactor_001a.py` 全绿）

* \[ \] 已执行 `python3 scripts/gen_code_index.py` 刷新 `docs/CODE_INDEX.md`

* \[ \] 确认**未执行 `git commit` / `git push`**

## 6. Gemini Code Review 与提交记录（由 Gemini 填写）

* **Review 结论**：Pending

* **核查项**：考卷覆盖 / 越界检查 / 200 行红线 / 兼容性 / 文档同步

* **标准 Commit Message**：待 Review 通过后生成