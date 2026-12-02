# 012b-chat-threads-api

- **状态**：Done（4 轮 0 返工完成开发、`verify.py` 全绿、Review Approved 并合入 master）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode

## 1. 目标与背景
基于 `012a` 落盘的 `ChatRepo` 与 `schemas/chat.py`，暴露 `/api/v1/rag/threads` REST 接口并完成鉴权与跨用户隔离。

## 2. 精确契约
- **新建 `backend/src/api/chat.py`**（`<= 100` 行，`APIRouter(prefix="/api/v1/rag/threads", tags=["rag-threads"])`）：
  - `GET ""` -> `list[ChatThreadOut]`（`get_current_auth`，调用 `repo.list_threads(auth.user_id)`）
  - `POST ""` -> `ChatThreadOut`（`get_current_auth`，调用 `repo.create_thread(auth.user_id, payload.title)`）
  - `GET "/{thread_id}"` -> `ChatThreadOut`（调用 `repo.get_thread(thread_id, auth.user_id)`，返回 `None` 抛 `404`）
  - `POST "/{thread_id}/messages"` -> `ChatMessageOut`（调用 `repo.add_message(thread_id, auth.user_id, payload.model_dump())`，返回 `None` 抛 `404`）
  - `DELETE "/{thread_id}"` -> `{"deleted": True}`（调用 `repo.delete_thread(thread_id, auth.user_id)`，返回 `False` 抛 `404`）
- **`backend/src/api/deps.py`**（`L13-L16` 引入 `ChatRepo`，`L44-L46` 后新增 `get_chat_repo(request: Request) -> ChatRepo`）。
- **`backend/src/main.py`**（`L11` 引入 `chat`，`L59` 后挂载 `app.include_router(chat.router)`）。

## 3. 允许修改文件与红线
- **允许新增**：`backend/src/api/chat.py`、`backend/tests/test_012b_chat_api.py`
- **允许修改**：`backend/src/api/deps.py`、`backend/src/main.py`
- **严禁触碰**：禁止修改 `init_db.sql`、`api/rag.py`、`frontend/` 及历史测试。

## 4. 不可篡改考卷（`backend/tests/test_012b_chat_api.py`）
| 用例 | 场景 | 预期结果 |
| :--- | :--- | :--- |
| TC-01 | 未鉴权拦截 | 不带 Token 请求 `GET /api/v1/rag/threads` 返回 `401` |
| TC-02 | CRUD 全链路 | 带用户 A Token 完成创建线程 → 追加消息 → 查询列表 → 删除线程（均 200） |
| TC-03 | 跨用户 404 隔离 | 用户 B 访问/删除用户 A 的 `thread_id` 返回 `404` |
