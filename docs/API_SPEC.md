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
| `GET` | `/api/v1/rag/documents` | 登录用户 | 列出知识库文档：无参返回 `DocumentOut[]`；传入 `page`（及可选 `page_size`/`keyword`/`doc_type=all\|law\|case`）返回分页结构 `PagedDocumentsOut` |
| `GET` | `/api/v1/rag/documents/{doc_id}/chunks` | 登录用户 | 查看指定文档的分块切片列表（`ChunkItem[]`） |
| `POST` | `/api/v1/rag/documents/upload` | 可写角色 | `multipart/form-data` 流式上传大文件，1MB 分块落盘 + SHA-256 去重 + 后台异步向量化 |
| `DELETE` | `/api/v1/rag/documents/{doc_id}` | 可写角色 | 删除文档及其关联切片 |
| `POST` | `/api/v1/rag/retrieve` | 登录用户 | 仅执行召回测试（支持 `hybrid`/`vector`/`bm25`、`top_k`、`law_boost_weight`、`doc_ids`），返回 `RetrieveResponse`（含 `sources` 与 `traces`） |
| `POST` | `/api/v1/rag/ask` | 登录用户 | 执行四路检索 + 可选北大法宝对照 + 溯源问答，返回 `AskResponse` |
| `POST` | `/api/v1/rag/ask/stream` | 登录用户 | SSE 流式问答（`text/event-stream`）：依次推送 `event: retrieval` → `event: delta` → `event: done`（异常时 `event: error`） |

### 2.1 Agentic RAG 字段（backlog 002，全部向后兼容）

**请求新增字段（同时适用于 `/retrieve` 与 `/ask`，经 `AskRequest`）：**

| 字段 | 类型 | 默认 | 说明 |
| :--- | :--- | :--- | :--- |
| `history` | `list[{role, content}]` | `[]` | 多轮对话历史，服务端只取最近 6 条；含指代词追问时改写为独立检索句 |
| `min_score` | `float`（0.0~1.0） | `0.0` | 低分拒答阈值，按最高 `vector_score`（非 RRF 融合分）判定；`0.0` 关闭护栏 |
| `auto_mcp_fallback` | `bool` | `false` | 本地低分且未显式开 `enable_pkulaw` 时，是否自动调用北大法宝 MCP 补查 |

**响应新增字段（`RetrieveResponse`；`AskResponse` 自动继承）：**

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `rewritten_query` | `string \| null` | 发生指代改写时的独立检索词；未改写为 `null` |
| `refused` | `bool` | 是否触发低分拒答护栏；为 `true` 时 `/ask` 不调用回答 LLM |
| `mcp_fallback_triggered` | `bool` | 是否由低分自动触发了北大法宝 MCP 补查 |

> 低分且 MCP 补查命中有效条目时 `refused=false`，`/ask` 返回注明「本地知识库相关性低于阈值，已自动触发北大法宝 MCP 补查」的整理结果；补查仍无有效条目时维持拒答（`/ask` 返回以「未在本地知识库中检索到足够相关的法条或案例」开头的文案）。

### 2.2 跨平台中文 BM25 与可选 Rerank 精排（backlog 003）

**请求新增字段（`AskRequest`，同时适用于 `/retrieve` 与 `/ask`）：**

| 字段 | 类型 | 默认 | 说明 |
| :--- | :--- | :--- | :--- |
| `enable_rerank` | `bool` | `false` | 对四路融合候选二次精排：融合先保留 `max(top_k*2, 10)` 条候选喂给 Rerank，再截回 `top_k` 并保留法条保底配额 |

**Rerank Trace**：响应 `traces` 在 `4_fusion` 之后新增 `step="4.5_rerank"`，`detail` 含 `provider`（`http`/`local`）、`degraded`、`elapsed_ms`、`candidate_count`、`final_count`。配置 `RERANK_BASE_URL` 时调用兼容 `POST {base}/rerank`（`{model, query, documents, top_n}` → `results:[{index, relevance_score}]`）的服务；未配置或接口 500/超时时安全降级为本地「查询词面覆盖率 + 实体法条锚点」重排，`degraded=true` 且不向客户端抛 500。

**内部加固（接口无变化）**：中文 BM25 入库 `tsv` 与查询 `tsquery` 统一经 `encode_bm25_tokens` 编码为纯 ASCII 词元，使 PostgreSQL `simple` 配置在 macOS / Windows / Linux 任意 libc locale 下命中一致（修复 macOS PG17 把汉字归类为 blank 致中文 0 命中）。存量切片用 `python backend/scripts/rebuild_bm25_tsv.py` 幂等回填。

### 2.3 相邻切片扩窗与多轮案情槽位（backlog 007 / 013）

- **请求新增字段（`AskRequest`）**：`enable_context_window: bool = False`（开启后批量查询命中切片的前后相邻块，取前块末尾 220 字 + 当前块 + 后块开头 220 字写入 `SourceChunk.context_text`，不改写原 `content`）；`answer_style: string = "standard"`（`"standard"` 标准四段问答 | `"synthesis"` ima 级多案例全景归纳）。
- **响应新增字段**：`SourceChunk.context_text: string | null`；`RetrieveResponse.case_slots: dict[string, string]`（自动从 `history` 与 `question` 累积提取 `tenure`、`salary`、`termination_reason`、`evidence`，并在 `/ask` 注入 `[已确认案情背景]` Prompt 前缀）；`RetrieveResponse.case_cards: CaseCard[]`（`answer_style="synthesis"` 时返回按 `doc_id` 去重聚合的结构化法条/案例卡片）；`traces` 新增 `step="4.2_context_window"`。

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
| `GET` | `/api/v1/rag/law-graph` | 登录用户 | 聚合已就绪案例的实体法条锚点、完整法条正文（`full_text`/`source_file`/`source_chunk_index`）、胜败倾向分布及裁判逻辑链，返回 `LawGraphResponse` |
| `POST` | `/api/v1/rag/compensation/estimate` | 登录用户 | 纯规则确定性试算劳动法 `N / N+1 / 2N` 经济补偿、未签合同双倍工资差额与 3 倍社平封顶（010），返回 `CompensationResult` |

## 5. 评测集与批量回归门禁（`api/eval.py`）

| 方法 | 路径 | 权限 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/rag/eval/cases` | 登录用户 | 列出全部评测用例及最近命中结果（`EvalCaseOut[]`，含 009 计划新增的 `context_history` / `last_faithful` / `last_faithfulness_detail`） |
| `POST` | `/api/v1/rag/eval/cases` | 可写角色 | 新增单条评测用例（支持 `context_history`） |
| `PUT` | `/api/v1/rag/eval/cases/{case_id}` | 可写角色 | 修改评测用例 |
| `DELETE` | `/api/v1/rag/eval/cases/{case_id}` | 可写角色 | 删除评测用例 |
| `POST` | `/api/v1/rag/eval/generate` | 可写角色 | 基于知识库切片自动生成测试题（规则提取或 LLM 出题） |
| `POST` | `/api/v1/rag/eval/run` | 登录用户 | 批量运行评测集并返回整体命中率、逐题详情；支持 `?with_faithfulness=true` 参数校验 `[n]` 角标与法条忠实度并写回 `last_faithful` |

## 6. 多轮会话线程持久化（`api/chat.py`，012 规划）

| 方法 | 路径 | 权限 | 说明 |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/rag/threads` | 登录用户 | 列出当前用户最近 10 个会话线程（含最近 20 条消息，按 `user_id` 隔离） |
| `POST` | `/api/v1/rag/threads` | 登录用户 | 新建会话线程 |
| `GET` | `/api/v1/rag/threads/{thread_id}` | 登录用户 | 获取指定线程及消息（非本人返回 `404`） |
| `POST` | `/api/v1/rag/threads/{thread_id}/messages` | 登录用户 | 向指定线程追加一轮问答记录（非本人返回 `404`） |
| `DELETE` | `/api/v1/rag/threads/{thread_id}` | 登录用户 | 删除指定线程并级联清理消息（非本人返回 `404`） |
