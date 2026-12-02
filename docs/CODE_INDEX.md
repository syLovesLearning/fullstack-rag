# CODE_INDEX.md — Auto-Generated Structural Map (Agent-Readable)

> Do NOT edit manually. Run `python scripts/gen_code_index.py` after file/symbol changes.

## 1. Backend Modules (`backend/src/`)

| File | Lines | Exports | Internal Deps | Summary |
| :--- | :--- | :--- | :--- | :--- |
| `backend/src/api/auth.py` | `85/200` | dev_login, register, login, get_me, passcode_login, get_auth_mode | src.api.deps, src.config, src.repositories.user_repo, src.schemas.auth | 鉴权接口：支持开发一键登录、个人密钥门禁、正式注册与密码登录。 |
| `backend/src/api/cases.py` | `135/200` | estimate_compensation_endpoint, get_law_graph, reextract_document | src.api.deps, src.config, src.repositories.rag_repo, src.schemas.auth, src.schemas.compensation, src.schemas.law_graph, src.schemas.rag, src.services.compensation_service, src.services.law_graph_service | 案例结构化摘录（诉求-事实-法条-判定链、发起者、违法行为与诉讼成本）与法条→案例关联图谱接口。 |
| `backend/src/api/chat.py` | `70/200` | list_threads, create_thread, get_thread, add_message, delete_thread | src.api.deps, src.repositories.chat_repo, src.schemas.auth, src.schemas.chat | 012b 会话线程 REST 接口（/api/v1/rag/threads，按登录用户严格隔离）。 |
| `backend/src/api/deps.py` | `92/200` | create_access_token, get_user_repo, get_rag_repo, get_eval_repo, get_chat_repo, get_pkulaw_client, get_ingest_service, get_rag_service, get_eval_service, get_current_auth, require_writable | src.config, src.infra.embeddings, src.infra.pkulaw_mcp, src.repositories.chat_repo, src.repositories.eval_repo, src.repositories.rag_repo, src.repositories.user_repo, src.schemas.auth, src.services.eval_service, src.services.ingest_service, src.services.rag_service | FastAPI 依赖注入装配与 JWT 鉴权。 |
| `backend/src/api/eval.py` | `87/200` | list_eval_cases, create_eval_case, update_eval_case, delete_eval_case, generate_eval_cases, run_eval_suite | src.api.deps, src.repositories.eval_repo, src.schemas.auth, src.schemas.rag, src.services.eval_service | RAG 测试集维护与批量命中率评测路由。 |
| `backend/src/api/rag.py` | `141/200` | list_documents, list_document_chunks, upload_document, delete_document, retrieve_chunks, ask_question, ask_question_stream | src.api.deps, src.config, src.repositories.rag_repo, src.schemas.auth, src.schemas.rag, src.services.ingest_service, src.services.rag_service, src.services.rag_stream_service | RAG 路由：大文件流式上传、切片检视、召回命中测试与问答（MCP 路由见 rag_mcp.py）。 |
| `backend/src/api/rag_mcp.py` | `85/200` | get_pkulaw_status, mcp_post_raw, mcp_fetch_data | src.api.deps, src.config, src.infra.pkulaw_mcp, src.repositories.rag_repo, src.schemas.auth, src.schemas.rag, src.services.ingest_service | 014b：北大法宝 MCP 状态与抓取路由，HTTP 路径保持 /api/v1/rag/... 不变。 |
| `backend/src/config.py` | `54/200` | Settings | - | 全局配置：优先向上查找 .env；找不到时回落到 backend/.env。 |
| `backend/src/infra/embeddings.py` | `125/200` | LocalHashEmbedding, OpenAICompatEmbedding, create_embedding_model | src.config | LlamaIndex 向量模型抽象层：默认确定性本地哈希向量（零依赖可测命中），预留本地/云端切换口子。 |
| `backend/src/infra/http_client.py` | `12/200` | create_http_client, close_http_client | - | 全局异步 HTTPX 客户端生命周期管理（供 LLM / 视觉模型长耗时调用复用连接池）。 |
| `backend/src/infra/law_linker.py` | `91/200` | cn_to_int, int_to_cn, is_law_doc, extract_substantive_articles, build_case_like_patterns | - | 实体劳动法条提取与中文/阿拉伯条号归一化（屏蔽民诉法等程序法，用于法条→案例关联检索）。 |
| `backend/src/infra/migrate.py` | `44/200` | run_migrate | src.config | 跨平台数据库自动建库与建表脚本：初始化 PG_DSN 并执行 init_db.sql。 |
| `backend/src/infra/pkulaw_mcp.py` | `192/200` | parse_mcp_items, PkulawMcpClient | src.config | 北大法宝 Streamable HTTP MCP 客户端：完全对齐 Postman 直连格式，支持案例/法条一键检索与解析。 |
| `backend/src/infra/postgres.py` | `21/200` | create_pg_pool, close_pg_pool | - | PostgreSQL 异步连接池生命周期管理（psycopg3）。 |
| `backend/src/infra/tokenizer.py` | `37/200` | tokenize_for_bm25, encode_bm25_tokens | - | 中英文混合分词器：将中文连续片段拆为单字+双字词组，使 PostgreSQL simple tsvector 原生支持中文 BM25。 |
| `backend/src/main.py` | `66/200` | lifespan, catch_exceptions_middleware, health | src.api, src.config, src.infra.http_client, src.infra.postgres | FastAPI 应用入口：托管 PostgreSQL 连接池、HTTPX 客户端与全局异常日志。 |
| `backend/src/repositories/chat_repo.py` | `113/200` | ChatRepo | - | 012a 会话线程与消息数据仓库（按 user_id 严格隔离）。 |
| `backend/src/repositories/eval_repo.py` | `78/200` | EvalRepo | - | RAG 测试集与评测结果数据仓库。 |
| `backend/src/repositories/rag_repo.py` | `172/200` | RagRepo | src.infra.tokenizer, src.repositories.rag_search_repo | RAG 文档与切片数据仓库（多路只读检索见 `rag_search_repo.RagSearchMixin`）。 |
| `backend/src/repositories/rag_search_repo.py` | `198/200` | RagSearchMixin | src.infra.tokenizer | RAG 多路检索查询 Mixin：pgvector 向量 / tsvector BM25 / 独立法条通道 / 法条→案例关联。 |
| `backend/src/repositories/user_repo.py` | `90/200` | UserRepo | - | 用户与权限数据仓库（支持角色、分组与 PBKDF2 密码校验）。 |
| `backend/src/schemas/auth.py` | `35/200` | AuthContext, DevLoginRequest, RegisterRequest, LoginRequest, PasscodeLoginRequest | - | 鉴权上下文与登录注册请求模型。 |
| `backend/src/schemas/chat.py` | `41/200` | ChatMessageCreate, ChatMessageOut, ChatThreadCreate, ChatThreadOut | - | 012a 多轮会话持久化 Pydantic 模型（线程 / 消息）。 |
| `backend/src/schemas/compensation.py` | `28/200` | CompensationRequest, CompensationResult | - | 010 确定性赔偿试算 Schema（纯规则，不依赖 LLM / 数据库）。 |
| `backend/src/schemas/law_graph.py` | `47/200` | FavorStats, LawNode, CaseNode, LawCaseEdge, LawGraphResponse | - | 004/005 法条→案例关联图谱与完整法条正文 Pydantic 模型。 |
| `backend/src/schemas/rag.py` | `195/200` | DocumentOut, ChunkItem, AskRequest, SourceChunk, CaseCard, PkulawHit, McpFetchRequest, McpFetchResponse, TraceStep, RetrieveResponse, AskResponse, EvalCaseCreate, EvalCaseUpdate, EvalCaseOut, EvalGenerateRequest, McpRawPostRequest, PagedDocumentsOut | - | RAG 检索 Trace、双路混合检索、法条→案例关联增强与评测集模型。 |
| `backend/src/services/case_card_service.py` | `91/200` | build_case_cards, format_cards_for_prompt | src.infra.law_linker, src.schemas.rag | 013a 结构化案例/法条卡片提取与 Prompt 格式化（纯内存聚合，无 IO 副作用）。 |
| `backend/src/services/compensation_service.py` | `123/200` | parse_tenure_months, parse_salary_yuan, calc_n_years, estimate_compensation | src.schemas.compensation | 010 纯规则赔偿试算引擎：零 IO、零 LLM、零数据库，数字 100% 可预测可审计。 |
| `backend/src/services/eval_service.py` | `165/200` | EvalService | src.config, src.infra.law_linker, src.repositories.eval_repo, src.repositories.rag_repo, src.schemas.rag, src.services.rag_service | 测试集自动生成（支持本地规则提取与 LLM 生成）及批量召回评测服务。 |
| `backend/src/services/ingest_service.py` | `177/200` | IngestService | src.config, src.repositories.rag_repo | 基于 LlamaIndex 与 Markdown 标题结构的流式解析、切片与分批向量化入库服务。 |
| `backend/src/services/law_graph_service.py` | `149/200` | LawGraphService | src.infra.law_linker, src.schemas.law_graph | 004/005 法条→案例关联图谱聚合服务（纯内存聚合 + 完整法条原文切片反查）。 |
| `backend/src/services/rag_agent_helpers.py` | `182/200` | rewrite_query, compute_max_relevance, should_refuse, format_pkulaw_hits, generate_answer, resolve_guard_and_pkulaw | src.config, src.schemas.rag, src.services.rag_context_builder, src.services.rag_fusion | 002 Agentic RAG 辅助逻辑：多轮指代改写、相关性归一、低分拒答与 MCP 命中格式化。 |
| `backend/src/services/rag_context_builder.py` | `95/200` | extract_case_slots, format_case_slots_prefix, expand_sources_window | src.schemas.rag | 007 上下文扩窗与多轮案情槽位提取服务。 |
| `backend/src/services/rag_fusion.py` | `109/200` | chunk_reference, format_citations, fuse_rrf | src.infra.law_linker, src.schemas.rag | RAG 纯逻辑工具：引用标签提取、引用清单格式化与四路 RRF 融合。 |
| `backend/src/services/rag_service.py` | `185/185` | RagService | src.config, src.infra.law_linker, src.infra.pkulaw_mcp, src.infra.tokenizer, src.repositories.rag_repo, src.schemas.rag, src.services.rag_agent_helpers, src.services.rag_context_builder, src.services.rag_fusion, src.services.rerank_service | RAG 多路融合检索编排与 Trace 服务：融合见 rag_fusion，改写/拒答/MCP 兜底见 rag_agent_helpers，Rerank 精排见 rerank_service。 |
| `backend/src/services/rag_stream_service.py` | `138/200` | format_sse, stream_ask | src.config, src.schemas.rag, src.services.case_card_service, src.services.rag_agent_helpers, src.services.rag_context_builder, src.services.rag_fusion, src.services.rag_service | 008 SSE 流式问答服务：先推送检索 Trace 与命中片段，再流式推送回答增量。 |
| `backend/src/services/rerank_service.py` | `100/200` | apply_law_floor, RerankService | src.config, src.infra.law_linker, src.infra.tokenizer, src.schemas.rag | 003 可选 Rerank 精排层。 |

## 2. Registered HTTP Routes

| Method | Path | Handler |
| :--- | :--- | :--- |
| `POST` | `/api/v1/auth/dev-login` | `auth.py:dev_login` |
| `POST` | `/api/v1/auth/register` | `auth.py:register` |
| `POST` | `/api/v1/auth/login` | `auth.py:login` |
| `GET` | `/api/v1/auth/me` | `auth.py:get_me` |
| `POST` | `/api/v1/auth/passcode-login` | `auth.py:passcode_login` |
| `GET` | `/api/v1/auth/mode` | `auth.py:get_auth_mode` |
| `POST` | `/api/v1/rag/compensation/estimate` | `cases.py:estimate_compensation_endpoint` |
| `GET` | `/api/v1/rag/law-graph` | `cases.py:get_law_graph` |
| `POST` | `/api/v1/rag/documents/{doc_id}/reextract` | `cases.py:reextract_document` |
| `GET` | `/api/v1/rag/threads` | `chat.py:list_threads` |
| `POST` | `/api/v1/rag/threads` | `chat.py:create_thread` |
| `GET` | `/api/v1/rag/threads/{thread_id}` | `chat.py:get_thread` |
| `POST` | `/api/v1/rag/threads/{thread_id}/messages` | `chat.py:add_message` |
| `DELETE` | `/api/v1/rag/threads/{thread_id}` | `chat.py:delete_thread` |
| `GET` | `/api/v1/rag/eval/cases` | `eval.py:list_eval_cases` |
| `POST` | `/api/v1/rag/eval/cases` | `eval.py:create_eval_case` |
| `PUT` | `/api/v1/rag/eval/cases/{case_id}` | `eval.py:update_eval_case` |
| `DELETE` | `/api/v1/rag/eval/cases/{case_id}` | `eval.py:delete_eval_case` |
| `POST` | `/api/v1/rag/eval/generate` | `eval.py:generate_eval_cases` |
| `POST` | `/api/v1/rag/eval/run` | `eval.py:run_eval_suite` |
| `GET` | `/api/v1/rag/documents` | `rag.py:list_documents` |
| `GET` | `/api/v1/rag/documents/{doc_id}/chunks` | `rag.py:list_document_chunks` |
| `POST` | `/api/v1/rag/documents/upload` | `rag.py:upload_document` |
| `DELETE` | `/api/v1/rag/documents/{doc_id}` | `rag.py:delete_document` |
| `POST` | `/api/v1/rag/retrieve` | `rag.py:retrieve_chunks` |
| `POST` | `/api/v1/rag/ask` | `rag.py:ask_question` |
| `POST` | `/api/v1/rag/ask/stream` | `rag.py:ask_question_stream` |
| `GET` | `/api/v1/rag/pkulaw/status` | `rag_mcp.py:get_pkulaw_status` |
| `POST` | `/api/v1/rag/mcp/post` | `rag_mcp.py:mcp_post_raw` |
| `POST` | `/api/v1/rag/mcp/fetch` | `rag_mcp.py:mcp_fetch_data` |
| `GET` | `/health` | `main.py:health` |

## 3. Frontend Modules (`frontend/src/`)

| File | Lines | Exports / Component |
| :--- | :--- | :--- |
| `frontend/src/api/chatClient.ts` | `41/200` | ChatMessageDto, ChatThreadDto, listThreads, createThreadApi, appendThreadMessageApi, deleteThreadApi |
| `frontend/src/api/client.ts` | `75/200` | UserInfo, AuthResponse, apiUrl, apiRequest, fetchAuthMode, devLogin, passcodeLogin, loginUser, registerUser, fetchMe |
| `frontend/src/api/compensationClient.ts` | `29/200` | CompensationRequest, CompensationResult, estimateCompensation |
| `frontend/src/api/lawGraphClient.ts` | `51/200` | FavorStats, LawNode, CaseNode, LawCaseEdge, LawGraphResponse, fetchLawGraph |
| `frontend/src/api/ragClient.ts` | `197/200` | ClaimItem, CaseDetail, RagDocument, ChunkItem, TraceStep, SourceChunk, PkulawHit, CaseCard, RetrieveResponse, AskResponse, EvalCase, fetchPkulawStatus, PagedDocuments, listDocuments, listDocumentsPaged, listDocumentChunks, deleteDocument, uploadDocument, retrieveChunks, askQuestion, listEvalCases, createEvalCase, updateEvalCase, deleteEvalCase, generateEvalCases, runEvalSuite, McpFetchResponse, fetchMcpData, postMcpRaw, reextractDocument |
| `frontend/src/api/ragStreamClient.ts` | `64/200` | StreamAskHandlers, streamAskQuestion |
| `frontend/src/App.vue` | `66/200` | App |
| `frontend/src/components/CaseCardsPanel.vue` | `82/200` | CaseCardsPanel |
| `frontend/src/components/CasePostRunnerView.vue` | `175/200` | CasePostRunnerView |
| `frontend/src/components/CaseTableView.vue` | `129/200` | CaseTableView |
| `frontend/src/components/ChatThreadPanel.vue` | `96/200` | ChatThreadPanel |
| `frontend/src/components/ChunkInspector.vue` | `70/200` | ChunkInspector |
| `frontend/src/components/CompensationCard.vue` | `107/200` | CompensationCard |
| `frontend/src/components/EvalManager.vue` | `163/200` | EvalManager |
| `frontend/src/components/KnowledgeBaseView.vue` | `126/200` | KnowledgeBaseView |
| `frontend/src/components/LaborLawSpecialView.vue` | `159/200` | LaborLawSpecialView |
| `frontend/src/components/LawCaseGraphView.vue` | `171/200` | LawCaseGraphView |
| `frontend/src/components/McpInspector.vue` | `170/200` | McpInspector |
| `frontend/src/components/PasscodeGate.vue` | `60/200` | PasscodeGate |
| `frontend/src/components/RetrievalComparePanel.vue` | `61/200` | RetrievalComparePanel |
| `frontend/src/components/TracePanel.vue` | `94/200` | TracePanel |
| `frontend/src/components/WorkspaceSidebar.vue` | `70/200` | WorkspaceSidebar |
| `frontend/src/composables/useChatHistory.ts` | `199/200` | ChatRecord, ChatThread, useChatHistory |
| `frontend/src/data/pkulawPresets.ts` | `52/200` | PkulawPreset, PKULAW_PRESETS, PKULAW_FIELD_ZH |
| `frontend/src/main.ts` | `5/200` | - |
| `frontend/src/utils/richCitation.ts` | `28/200` | escapeHtml, renderRichText |
| `frontend/src/views/RagWorkspaceView.vue` | `199/200` | RagWorkspaceView |

## 4. Automated Test Suite (`backend/tests/`)

| Test File | Cases | Scope / Spec |
| :--- | :--- | :--- |
| `backend/tests/test_005_trace_kb_and_law_text.py` | `7` | 005 全链路 Trace、知识库分页与图谱完整法条正文 — 不可篡改考卷（TC-01 ~ TC-06）。 |
| `backend/tests/test_006_frontend_line_guard.py` | `4` | 006 多会话线程与富文本引用 — 不可篡改考卷（TC-01 ~ TC-04）。 |
| `backend/tests/test_007_context_window_and_slots.py` | `6` | 007 相邻切片扩窗与多轮案情槽位 — 不可篡改考卷（TC-01 ~ TC-05）。 |
| `backend/tests/test_008_stream_and_faithfulness.py` | `4` | 008 SSE 流式问答与上下文忠实度评测 — 不可篡改考卷（TC-01 ~ TC-04）。 |
| `backend/tests/test_009_agentic_ui_and_evals.py` | `5` | 009 前后端闭环与忠实度评测门禁 — 不可篡改考卷（TC-01 ~ TC-05）。 |
| `backend/tests/test_010_compensation.py` | `6` | 010 确定性劳动法赔偿试算器 — 不可篡改考卷（TC-01 ~ TC-06）。 |
| `backend/tests/test_012a_chat_repo.py` | `3` | 012a 会话线程与消息持久化 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。 |
| `backend/tests/test_012b_chat_api.py` | `3` | 012b 会话线程 REST 接口 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。 |
| `backend/tests/test_012c_chat_sync.py` | `2` | 012c 前端线程同步 — 不可篡改考卷（TC-01 ~ TC-02，ACI 路标）。 |
| `backend/tests/test_013a_case_cards_synthesis.py` | `3` | 013a 结构化案例/法条卡片与 synthesis 全景归纳 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。 |
| `backend/tests/test_013b_case_cards_ui.py` | `3` | 013b IMA 案例卡片 UI 接线 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。 |
| `backend/tests/test_014a_group_isolation_repo.py` | `3` | 014a 库表分组字段与 Repo 可见性过滤 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。 |
| `backend/tests/test_014b_group_isolation_api.py` | `3` | 014b API 分组隔离接线 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。 |
| `backend/tests/test_agentic_002.py` | `8` | 002 Agentic RAG — 不可篡改考卷（TC-01 ~ TC-06）。 |
| `backend/tests/test_api_routes.py` | `9` | 接口冒烟测试：路由装配、鉴权、请求校验与响应结构（依赖注入 fake，不依赖数据库）。 |
| `backend/tests/test_api_smoke.py` | `2` | RAG 双路检索（向量 + BM25 RRF）、Trace 与测试集接口冒烟测试。 |
| `backend/tests/test_bm25_rerank_003.py` | `6` | 003 跨平台中文 BM25 加固 + 可选 Rerank 精排 — 不可篡改考卷（TC-01 ~ TC-05）。 |
| `backend/tests/test_fix_001_timeline_ttft.py` | `3` | fix-001 问诊时间线与首字延迟 — 不可篡改考卷（TC-01 ~ TC-03）。 |
| `backend/tests/test_fix_002_order_and_cite_jump.py` | `3` | fix-002 对话置顶与引用角标下钻 — 不可篡改考卷（TC-01 ~ TC-03）。 |
| `backend/tests/test_fix_003_law_match_and_ui.py` | `2` | fix-003 法条正文精确匹配与 UI 宽度 — 不可篡改考卷（TC-01 ~ TC-02）。 |
| `backend/tests/test_law_graph_004.py` | `5` | 004 法条→案例关联图谱与裁判逻辑下钻 — 不可篡改考卷（TC-01 ~ TC-05）。 |
| `backend/tests/test_refactor_001a.py` | `6` | 001A 拆分超 200 行核心模块 — 不可篡改考卷（TC-01 ~ TC-05）。 |
| `backend/tests/test_repo_db.py` | `6` | 仓库层集成测试（使用独立 rag_db_test；PostgreSQL 不可用时自动跳过）。 |
| `backend/tests/test_unit_core.py` | `18` | 纯函数单元测试：MCP 解析、引用提取、向量编码、中英文分词（不依赖数据库）。 |
