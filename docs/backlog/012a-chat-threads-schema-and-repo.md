# 012a-chat-threads-schema-and-repo

- **状态**：Approved（`012` 竖切第 1 单：数据表 + Schema + Repo + PG 单测，允许 ZCode 立即施工）
- **提出日期**：2026-12-02
- **责任分工**：规约 / 考卷 / Review = Gemini ｜ 施工 / 单测 / `verify.py` = ZCode

## 1. 目标与背景
将多轮会话线程从纯浏览器 `localStorage` 升级为 PostgreSQL 持久化。本微单仅完成底层表结构、`Pydantic` 模型与 `ChatRepo` 数据仓库，按 `user_id` 严格隔离。

## 2. 精确契约与修改指南（严守 `<= 200` 行）
- **`backend/scripts/init_db.sql`**（末尾追加，幂等建表与索引）：
  - `chat_threads`：`id UUID PRIMARY KEY DEFAULT gen_random_uuid()`、`user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE`、`title TEXT NOT NULL DEFAULT '新会话'`、`created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`、`updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`；索引 `idx_chat_threads_user (user_id, updated_at DESC)`。
  - `chat_messages`：`id UUID PRIMARY KEY DEFAULT gen_random_uuid()`、`thread_id UUID NOT NULL REFERENCES chat_threads(id) ON DELETE CASCADE`、`mode TEXT NOT NULL DEFAULT 'ask'`、`question TEXT NOT NULL`、`answer TEXT NOT NULL DEFAULT ''`、`meta_info TEXT NOT NULL DEFAULT ''`、`elapsed_ms INTEGER NOT NULL DEFAULT 0`、`ttft_ms INTEGER`、`rewritten_query TEXT`、`refused BOOLEAN NOT NULL DEFAULT FALSE`、`mcp_fallback BOOLEAN NOT NULL DEFAULT FALSE`、`traces JSONB NOT NULL DEFAULT '[]'::jsonb`、`sources JSONB NOT NULL DEFAULT '[]'::jsonb`、`pkulaw_sources JSONB NOT NULL DEFAULT '[]'::jsonb`、`created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()`；索引 `idx_chat_messages_thread (thread_id, created_at DESC)`。
- **新建 `backend/src/schemas/chat.py`**（`<= 70` 行）：
  - `ChatMessageCreate`（含 `mode, question, answer, meta_info, elapsed_ms, ttft_ms, rewritten_query, refused, mcp_fallback, traces, sources, pkulaw_sources`）；
  - `ChatMessageOut`（继承或含 `id: UUID`, `thread_id: UUID`, `created_at: datetime`）；
  - `ChatThreadCreate`（`title: str = "新会话"`）；
  - `ChatThreadOut`（`id, user_id, title, created_at, updated_at, messages: list[ChatMessageOut] = Field(default_factory=list)`）。
- **新建 `backend/src/repositories/chat_repo.py`**（`<= 140` 行）：
  - `class ChatRepo:`（`__init__(self, pool: AsyncConnectionPool)`）
  - `async def list_threads(self, user_id: UUID, limit: int = 10) -> list[dict[str, Any]]`：返回该用户最近 `limit` 个线程，并附带每个线程最近 20 条消息（按 `created_at DESC`）。
  - `async def create_thread(self, user_id: UUID, title: str = "新会话") -> dict[str, Any]`
  - `async def get_thread(self, thread_id: UUID, user_id: UUID, msg_limit: int = 20) -> dict[str, Any] | None`：不存在或非该用户返回 `None`。
  - `async def add_message(self, thread_id: UUID, user_id: UUID, data: dict[str, Any]) -> dict[str, Any] | None`：校验线程归属 `user_id`，若线程标题为 `'新会话'` 或 `'默认咨询会话'` 则自动更新为 `question[:24]` 并刷新 `updated_at = NOW()`；线程不存在或非本人返回 `None`。
  - `async def delete_thread(self, thread_id: UUID, user_id: UUID) -> bool`：仅删除归属该用户的线程。

## 3. 允许修改文件与红线
- **允许新增**：`backend/src/schemas/chat.py`、`backend/src/repositories/chat_repo.py`、`backend/tests/test_012a_chat_repo.py`
- **允许修改**：`backend/scripts/init_db.sql`
- **严禁触碰**：禁止修改任何 `api/`、`services/`、`frontend/` 及历史测试；全仓源码 `<= 200` 行。

## 4. 不可篡改考卷（`backend/tests/test_012a_chat_repo.py`，按 ACI 路标模板编写）
| 用例 | 场景 | 预期结果 |
| :--- | :--- | :--- |
| TC-01 | 建线程与消息落库 | 复用 `conftest.py:test_pg_dsn`，创建线程后 `add_message` 自动将 `'新会话'` 标题更新为问题前 24 字，`list_threads` 返回该线程及消息 |
| TC-02 | 跨用户隔离 | 用户 B 调用 `get_thread` / `add_message` / `delete_thread` 操作用户 A 的线程，均返回 `None` / `False`，A 数据完好 |
| TC-03 | 级联删除与行数红线 | 用户 A 删除线程后，`chat_messages` 对应记录级联清除；静态扫描 `chat.py` / `chat_repo.py` `<= 200` 行 |
