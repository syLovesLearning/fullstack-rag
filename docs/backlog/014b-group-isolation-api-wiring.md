# 014b-group-isolation-api-wiring

- **状态**：Draft（待 `014a` 合入 `master` 后改为 `Approved` 施工）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode

## 1. 目标与背景
将 `014a` 的分组过滤接入 `RagService`、`api/rag.py` 与 `api/cases.py`（`admin` 角色可全库可见，非 `admin` 按 `auth.groups` 过滤）。由于 `api/rag.py`（198/200）与 `rag_service.py`（185/185）已接近上限，本单先将 MCP 路由拆出为 `api/rag_mcp.py` 腾出空间再接线。

## 2. 精确契约
- **拆出 `backend/src/api/rag_mcp.py`**（`<= 100` 行）：迁出 `/pkulaw/status`、`/mcp/post`、`/mcp/fetch` 三条路由并在 `main.py` 挂载（路径不变）。
- **`backend/src/api/rag.py`**：
  - `upload_document` 支持可选 `groups: str = Form(default="public")` 写入 `visibility_groups`；
  - `list_documents`、`retrieve_chunks`、`ask_question`、`ask_question_stream` 对非 `admin` 用户按 `auth.groups` 过滤（`admin` 传 `None` 全库可见）。
- **`backend/src/services/rag_service.py`**：`retrieve(payload, user_groups: list[str] | None = None)` 与 `ask(payload, user_groups=None)` 透传 `user_groups` 至四路检索（保持 `<= 185` 行）。

## 3. 允许修改文件与红线
- **允许新增**：`backend/src/api/rag_mcp.py`、`backend/tests/test_014b_group_isolation_api.py`
- **允许修改**：`backend/src/api/rag.py`、`backend/src/main.py`、`backend/src/services/rag_service.py`、`backend/src/api/cases.py`
- **严禁触碰**：禁止修改 `init_db.sql`、`frontend/` 及历史测试。

## 4. 不可篡改考卷（`backend/tests/test_014b_group_isolation_api.py`）
| 用例 | 场景 | 预期结果 |
| :--- | :--- | :--- |
| TC-01 | 非 admin 分组隔离 | `role="user", groups=["public"]` 调用 `/documents` 与 `/retrieve`，不传 `["hr"]` 文档 |
| TC-02 | admin 全库可见 | `role="admin"` 调用 `/documents` 与 `/retrieve`，`user_groups=None` 返回全部分组 |
| TC-03 | 行数与路由不漂移 | `rag_service.py <= 185`，`rag.py` / `rag_mcp.py` `<= 200`，原有 MCP 路径 100% 不变 |
