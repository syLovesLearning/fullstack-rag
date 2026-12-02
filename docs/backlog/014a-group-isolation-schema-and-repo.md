# 014a-group-isolation-schema-and-repo

- **状态**：Approved（`014` 竖切第 1 单：库表分组字段 + Repo 可见性过滤，与 `012c` 零文件重叠，允许 ZCode 立即施工）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode

## 1. 目标与背景
`users` 表已有 `groups TEXT[]`（默认 `['public']`），但 `rag_documents` 缺少可见分组字段，所有用户都能看到并检索全库文档。本微单先完成数据库字段迁移与 `RagRepo` / `RagSearchMixin` 的向后兼容分组过滤。

## 2. 精确契约与修改指南（严守 `<= 200` 行）
- **`backend/scripts/init_db.sql`**（当前 115 行）：
  - 在 `rag_documents` 建表及幂等迁移处新增：`visibility_groups TEXT[] NOT NULL DEFAULT ARRAY['public']`，以及 GIN 索引 `idx_rag_documents_groups ON rag_documents USING gin (visibility_groups)`。
- **`backend/src/repositories/rag_repo.py`**（当前 159 行）：
  - `create_document(..., visibility_groups: list[str] | None = None)`：若传入非空 `visibility_groups` 则写入，否则默认为 `["public"]`（注意兼容旧调用不传该参）；
  - `list_documents(self, user_groups: list[str] | None = None)` 与 `list_documents_paged(..., user_groups: list[str] | None = None)`：当 `user_groups is not None` 时追加 `AND d.visibility_groups && %s::text[]`（若 `user_groups == []` 则无匹配返回空）；`user_groups is None` 时保持原行为全量返回（向后兼容旧测试）。
- **`backend/src/repositories/rag_search_repo.py`**（当前 183 行，余量 17 行，**勿加多余注释**）：
  - 在 `search_vector`、`search_bm25`、`search_law_chunks`、`search_cases_by_articles` 末尾均增加可选参数 `user_groups: list[str] | None = None`；
  - 当 `user_groups is not None` 时在 `WHERE` 追加 `AND d.visibility_groups && %s::text[]`（使用 1 行 helper 或紧凑条件，确保总行数 `<= 200`）。

## 3. 允许修改文件与红线
- **允许新增**：`backend/tests/test_014a_group_isolation_repo.py`
- **允许修改**：`backend/scripts/init_db.sql`、`backend/src/repositories/rag_repo.py`、`backend/src/repositories/rag_search_repo.py`
- **严禁触碰**：禁止修改 `api/`、`services/`、`frontend/`、`docs/PRD.md` 及历史测试；`rag_search_repo.py` 必须 `<= 200` 行。

## 4. 不可篡改考卷（`backend/tests/test_014a_group_isolation_repo.py`，按 ACI 路标模板编写）
| 用例 | 场景 | 预期结果 |
| :--- | :--- | :--- |
| TC-01 | 分组文档隔离列表 | 复用 `conftest.py:test_pg_dsn`，创建 `["hr"]` 与 `["public"]` 两篇 READY 文档：`list_documents(user_groups=["public"])` 仅返回 `public`；`list_documents(user_groups=["hr", "public"])` 返回两篇；`list_documents()`（None）向后兼容返回两篇 |
| TC-02 | 向量与 BM25 分组过滤 | `search_vector` 与 `search_bm25` 传入 `user_groups=["public"]` 时绝不召回 `["hr"]` 文档切片 |
| TC-03 | 行数红线扫描 | 静态检查 `rag_repo.py` 与 `rag_search_repo.py` 均 `<= 200` 行 |
