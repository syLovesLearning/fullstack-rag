# fix-003-law-graph-exact-match-and-ui-width

- **状态**：Done（2 轮熔断交回 Gemini 补全边界正则后通过，`verify.py` 全绿并合入 master）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode / DeepSeek Flash

## 1. 现象与根因（源自 009 全站 UI 实操测试）
1. **图谱法条正文匹配错位**：`RagSearchMixin.find_law_full_text()` 使用 `d.file_name ILIKE '%劳动合同法%'` 会误命中《劳动合同法实施条例》，且 `ILIKE '%第四十条%'` 缺少条号边界优先排序，导致选中“第四十条”时展示第 14 条切片；
2. **UI 宽度小瑕疵**：`RagWorkspaceView.vue` 中 `.num` 宽 `50px` 把 `0.35` 截断为 `0.3`；`CaseTableView.vue` 宽表导致页面底部出现横向滚动条。

## 2. 精确契约与修改指南（严守 `<= 200` 行）
- **`backend/src/repositories/rag_search_repo.py`（当前 177 行）**：
  - 修改 `find_law_full_text(self, law_name, cn_article, num_article)`：
    - 当 `law_name == "劳动合同法"`（不含“实施条例”）时，排除 `d.file_name ILIKE '%%实施条例%%'`；
    - 优先按“条号出现在行首或空格后（`c.content ~ ('(^|\\n|\\s)' || %s || '(\\s|$|　)')`）”排序，再按 `c.chunk_index ASC LIMIT 1`。
- **`frontend/src/views/RagWorkspaceView.vue`**：`.num` 宽度从 `50px` 调整为 `64px`。
- **`frontend/src/components/CaseTableView.vue`**：在 `<table>` 外层包裹 `<div class="tbl-wrap">` 并设置 `.tbl-wrap { width: 100%; overflow-x: auto; }`。

## 3. 允许修改文件与红线
- **允许新增**：`backend/tests/test_fix_003_law_match_and_ui.py`
- **允许修改**：`backend/src/repositories/rag_search_repo.py`、`frontend/src/views/RagWorkspaceView.vue`、`frontend/src/components/CaseTableView.vue`
- **严禁触碰**：不修改 `init_db.sql`、`law_linker.py`、`api/cases.py`；全仓源码 `<= 200` 行。

## 4. 不可篡改考卷（`backend/tests/test_fix_003_law_match_and_ui.py`）
| 用例 | 场景 | 预期结果 |
| :--- | :--- | :--- |
| TC-01 | PG 精确条号与条例隔离 | 在 `test_pg_dsn` 插入《劳动合同法》第14条/第40条与《劳动合同法实施条例》第6条，查 `("劳动合同法", "第四十条", "第40条")` 精准返回第 40 条；查 `("劳动合同法", "第四十七条", "第47条")` 不命中实施条例 |
| TC-02 | 回归与红线 | 运行 `python scripts/verify.py` 全部通过 |
