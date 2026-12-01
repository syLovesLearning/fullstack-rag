# API_SPEC.md — REST 接口契约（唯一真相源）

> **契约先行铁律**：任何路由路径、请求参数或响应结构变更，必须先更新本文件，再改 `backend/src/api/` 与 `frontend/src/api/`。
> 所有业务接口统一前缀 `/api/v1`。除 `/health` 与公开鉴权接口外，均需携带 `Authorization: Bearer <jwt>`。

## 1. 健康检查与鉴权（`api/auth.py`、`main.py`）

| 方法 | 路径 | 权限 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | 公开 | 服务健康检查，返回 `{"status": "ok"}` |
| `GET` | `/api/v1/auth/mode` | 公开 | 返回当前环境与是否启用门禁 `{env, require_passcode}` |
| `POST` | `/api/v1/auth/dev-login` | 公开（仅 dev） | 开发环境一键登录，返回 `{access_token, token_type, user}` |
| `POST` | `/api/v1/auth/passcode-login` | 公开 | 访客密钥门禁登录 |
| `POST` | `/api/v1/auth/register` | 公开 | 账号注册 |
| `POST` | `/api/v1/auth/login` | 公开 | 账号密码登录 |
| `GET` | `/api/v1/auth/me` | 登录用户 | 获取当前 `AuthContext` |

## 2. 文档入库、检索与问答（`api/rag.py`）

| 方法 | 路径 | 权限 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/rag/documents` | 登录用户 | 列出知识库文档及入库进度、案例抽取摘要（`DocumentOut[]`） |
| `GET` | `/api/v1/rag/documents/{doc_id}/chunks` | 登录用户 | 查看指定文档的分块切片列表（`ChunkItem[]`） |
| `POST` | `/api/v1/rag/documents/upload` | 可写角色 | `multipart/form-data` 流式上传大文件，1MB 分块落盘 + SHA-256 去重 + 后台异步向量化 |
| `DELETE` | `/api/v1/rag/documents/{doc_id}` | 可写角色 | 删除文档及其关联切片 |
| `POST` | `/api/v1/rag/retrieve` | 登录用户 | 仅执行召回测试（支持 `hybrid`/`vector`/`bm25`、`top_k`、`law_boost_weight`、`doc_ids`），返回 `RetrieveResponse`（含 `sources` 与 `traces`） |
| `POST` | `/api/v1/rag/ask` | 登录用户 | 执行四路检索 + 可选北大法宝对照 + 溯源问答，返回 `AskResponse` |

## 3. 北大法宝 MCP 接入（`api/rag.py`）

| 方法 | 路径 | 权限 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/rag/pkulaw/status` | 登录用户 | 检查服务端是否配置 `PKULAW_ACCESS_TOKEN` 与 MCP 网关地址 |
| `POST` | `/api/v1/rag/mcp/post` | 登录用户（入库需可写） | 通用 MCP POST 直连（与 Postman 对齐），`ingest_to_rag=true` 时自动整理为 Markdown 入库 |
| `POST` | `/api/v1/rag/mcp/fetch` | 登录用户 | 封装好的法条/案例抓取接口，返回 `McpFetchResponse` |

## 4. 劳动法案例结构化抽取（`api/cases.py`）

| 方法 | 路径 | 权限 | 说明 |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/rag/documents/{doc_id}/reextract` | 可写角色 | 针对指定文书重新调用 LLM 抽取诉求-事实-法条-判项链、胜败倾向与诉讼成本并写回 `rag_documents` |

## 5. 评测集与批量回归门禁（`api/eval.py`）

| 方法 | 路径 | 权限 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/rag/eval/cases` | 登录用户 | 列出全部评测用例及最近命中结果（`EvalCaseOut[]`） |
| `POST` | `/api/v1/rag/eval/cases` | 可写角色 | 新增单条评测用例 |
| `PUT` | `/api/v1/rag/eval/cases/{case_id}` | 可写角色 | 修改评测用例 |
| `DELETE` | `/api/v1/rag/eval/cases/{case_id}` | 可写角色 | 删除评测用例 |
| `POST` | `/api/v1/rag/eval/generate` | 可写角色 | 基于知识库切片自动生成测试题（规则提取或 LLM 出题） |
| `POST` | `/api/v1/rag/eval/run` | 登录用户 | 批量运行评测集并返回整体命中率、MRR/排名与逐题详情 |
