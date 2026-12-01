# CODE_INDEX.md — Auto-Generated Structural Map (Agent-Readable)

> Do NOT edit manually. Run `python3 scripts/gen_code_index.py` after file/symbol changes.

## Backend (`backend/src/`)

| File | Exports | Internal Deps | Summary |
| :--- | :--- | :--- | :--- |
| `backend/src/api/auth.py` | dev_login, register, login, get_me, passcode_login, get_auth_mode | src.api.deps, src.config, src.repositories.user_repo, src.schemas.auth | 鉴权接口：支持开发一键登录、个人密钥门禁、正式注册与密码登录。 |
| `backend/src/api/cases.py` | estimate_compensation_endpoint, get_law_graph, reextract_document | src.api.deps, src.config, src.repositories.rag_repo, src.schemas.auth, src.schemas.compensation, src.schemas.law_graph, src.schemas.rag, src.services.compensation_service, src.services.law_graph_service | 案例结构化摘录（诉求-事实-法条-判定链、发起者、违法行为与诉讼成本）与法条→案例关联图谱接口。 |
| `backend/src/api/deps.py` | create_access_token, get_user_repo, get_rag_repo, get_eval_repo, get_pkulaw_client, get_ingest_service, get_rag_service, get_eval_service, get_current_auth, require_writable | src.config, src.infra.embeddings, src.infra.pkulaw_mcp, src.repositories.eval_repo, src.repositories.rag_repo, src.repositories.user_repo, src.schemas.auth, src.services.eval_service, src.services.ingest_service, src.services.rag_service | FastAPI 依赖注入装配与 JWT 鉴权。 |
| `backend/src/api/eval.py` | list_eval_cases, create_eval_case, update_eval_case, delete_eval_case, generate_eval_cases, run_eval_suite | src.api.deps, src.repositories.eval_repo, src.schemas.auth, src.schemas.rag, src.services.eval_service | RAG 测试集维护与批量命中率评测路由。 |
| `backend/src/api/rag.py` | get_pkulaw_status, mcp_post_raw, mcp_fetch_data, list_documents, list_document_chunks, upload_document, delete_document, retrieve_chunks, ask_question, ask_question_stream | src.api.deps, src.config, src.infra.pkulaw_mcp, src.repositories.rag_repo, src.schemas.auth, src.schemas.rag, src.services.ingest_service, src.services.rag_service, src.services.rag_stream_service | RAG 路由：大文件流式上传、切片检视、召回命中测试、MCP 文书/内容获取接口与问答。 |
| `backend/src/config.py` | Settings | - | 全局配置：优先向上查找 .env；找不到时回落到 backend/.env。 |
| `backend/src/infra/embeddings.py` | LocalHashEmbedding, OpenAICompatEmbedding, create_embedding_model | src.config | LlamaIndex 向量模型抽象层：默认确定性本地哈希向量（零依赖可测命中），预留本地/云端切换口子。 |
| `backend/src/infra/http_client.py` | create_http_client, close_http_client | - | 全局异步 HTTPX 客户端生命周期管理（供 LLM / 视觉模型长耗时调用复用连接池）。 |
| `backend/src/infra/law_linker.py` | cn_to_int, int_to_cn, is_law_doc, extract_substantive_articles, build_case_like_patterns | - | 实体劳动法条提取与中文/阿拉伯条号归一化（屏蔽民诉法等程序法，用于法条→案例关联检索）。 |
| `backend/src/infra/migrate.py` | run_migrate | src.config | 跨平台数据库自动建库与建表脚本：初始化 PG_DSN 并执行 init_db.sql。 |
| `backend/src/infra/pkulaw_mcp.py` | parse_mcp_items, PkulawMcpClient | src.config | 北大法宝 Streamable HTTP MCP 客户端：完全对齐 Postman 直连格式，支持案例/法条一键检索与解析。 |
| `backend/src/infra/postgres.py` | create_pg_pool, close_pg_pool | - | PostgreSQL 异步连接池生命周期管理（psycopg3）。 |
| `backend/src/infra/tokenizer.py` | tokenize_for_bm25, encode_bm25_tokens | - | 中英文混合分词器：将中文连续片段拆为单字+双字词组，使 PostgreSQL simple tsvector 原生支持中文 BM25。 |
| `backend/src/main.py` | lifespan, catch_exceptions_middleware, health | src.api, src.config, src.infra.http_client, src.infra.postgres | FastAPI 应用入口：托管 PostgreSQL 连接池、HTTPX 客户端与全局异常日志。 |
| `backend/src/repositories/eval_repo.py` | EvalRepo | - | RAG 测试集与评测结果数据仓库。 |
| `backend/src/repositories/rag_repo.py` | RagRepo | src.infra.tokenizer, src.repositories.rag_search_repo | RAG 文档与切片数据仓库（多路只读检索见 `rag_search_repo.RagSearchMixin`）。 |
| `backend/src/repositories/rag_search_repo.py` | RagSearchMixin | src.infra.tokenizer | RAG 多路检索查询 Mixin：pgvector 向量 / tsvector BM25 / 独立法条通道 / 法条→案例关联。 |
| `backend/src/repositories/user_repo.py` | UserRepo | - | 用户与权限数据仓库（支持角色、分组与 PBKDF2 密码校验）。 |
| `backend/src/schemas/auth.py` | AuthContext, DevLoginRequest, RegisterRequest, LoginRequest, PasscodeLoginRequest | - | 鉴权上下文与登录注册请求模型。 |
| `backend/src/schemas/compensation.py` | CompensationRequest, CompensationResult | - | 010 确定性赔偿试算 Schema（纯规则，不依赖 LLM / 数据库）。 |
| `backend/src/schemas/law_graph.py` | FavorStats, LawNode, CaseNode, LawCaseEdge, LawGraphResponse | - | 004/005 法条→案例关联图谱与完整法条正文 Pydantic 模型。 |
| `backend/src/schemas/rag.py` | DocumentOut, ChunkItem, AskRequest, SourceChunk, PkulawHit, McpFetchRequest, McpFetchResponse, TraceStep, RetrieveResponse, AskResponse, EvalCaseCreate, EvalCaseUpdate, EvalCaseOut, EvalGenerateRequest, McpRawPostRequest, PagedDocumentsOut | - | RAG 检索 Trace、双路混合检索、法条→案例关联增强与评测集模型。 |
| `backend/src/services/compensation_service.py` | parse_tenure_months, parse_salary_yuan, calc_n_years, estimate_compensation | src.schemas.compensation | 010 纯规则赔偿试算引擎：零 IO、零 LLM、零数据库，数字 100% 可预测可审计。 |
| `backend/src/services/eval_service.py` | EvalService | src.config, src.infra.law_linker, src.repositories.eval_repo, src.repositories.rag_repo, src.schemas.rag, src.services.rag_service | 测试集自动生成（支持本地规则提取与 LLM 生成）及批量召回评测服务。 |
| `backend/src/services/ingest_service.py` | IngestService | src.config, src.repositories.rag_repo | 基于 LlamaIndex 与 Markdown 标题结构的流式解析、切片与分批向量化入库服务。 |
| `backend/src/services/law_graph_service.py` | LawGraphService | src.infra.law_linker, src.schemas.law_graph | 004/005 法条→案例关联图谱聚合服务（纯内存聚合 + 完整法条原文切片反查）。 |
| `backend/src/services/rag_agent_helpers.py` | rewrite_query, compute_max_relevance, should_refuse, format_pkulaw_hits, generate_answer, resolve_guard_and_pkulaw | src.config, src.schemas.rag, src.services.rag_context_builder, src.services.rag_fusion | 002 Agentic RAG 辅助逻辑：多轮指代改写、相关性归一、低分拒答与 MCP 命中格式化。 |
| `backend/src/services/rag_context_builder.py` | extract_case_slots, format_case_slots_prefix, expand_sources_window | src.schemas.rag | 007 上下文扩窗与多轮案情槽位提取服务。 |
| `backend/src/services/rag_fusion.py` | chunk_reference, format_citations, fuse_rrf | src.infra.law_linker, src.schemas.rag | RAG 纯逻辑工具：引用标签提取、引用清单格式化与四路 RRF 融合。 |
| `backend/src/services/rag_service.py` | RagService | src.config, src.infra.law_linker, src.infra.pkulaw_mcp, src.infra.tokenizer, src.repositories.rag_repo, src.schemas.rag, src.services.rag_agent_helpers, src.services.rag_context_builder, src.services.rag_fusion, src.services.rerank_service | RAG 多路融合检索编排与 Trace 服务：融合见 rag_fusion，改写/拒答/MCP 兜底见 rag_agent_helpers，Rerank 精排见 rerank_service。 |
| `backend/src/services/rag_stream_service.py` | format_sse, stream_ask | src.config, src.schemas.rag, src.services.rag_agent_helpers, src.services.rag_context_builder, src.services.rag_fusion, src.services.rag_service | 008 SSE 流式问答服务：先推送检索 Trace 与命中片段，再流式推送回答增量。 |
| `backend/src/services/rerank_service.py` | apply_law_floor, RerankService | src.config, src.infra.law_linker, src.infra.tokenizer, src.schemas.rag | 003 可选 Rerank 精排层。 |

## Frontend (`frontend/src/`)

| File | Exports / Component |
| :--- | :--- |
| `frontend/src/api/client.ts` | UserInfo, AuthResponse, apiUrl, apiRequest, fetchAuthMode, devLogin, passcodeLogin, loginUser, registerUser, fetchMe |
| `frontend/src/api/compensationClient.ts` | CompensationRequest, CompensationResult, estimateCompensation |
| `frontend/src/api/lawGraphClient.ts` | FavorStats, LawNode, CaseNode, LawCaseEdge, LawGraphResponse, fetchLawGraph |
| `frontend/src/api/ragClient.ts` | ClaimItem, CaseDetail, RagDocument, ChunkItem, TraceStep, SourceChunk, PkulawHit, RetrieveResponse, AskResponse, EvalCase, fetchPkulawStatus, PagedDocuments, listDocuments, listDocumentsPaged, listDocumentChunks, deleteDocument, uploadDocument, retrieveChunks, askQuestion, listEvalCases, createEvalCase, updateEvalCase, deleteEvalCase, generateEvalCases, runEvalSuite, McpFetchResponse, fetchMcpData, postMcpRaw, reextractDocument |
| `frontend/src/api/ragStreamClient.ts` | StreamAskHandlers, streamAskQuestion |
| `frontend/src/App.vue` | App |
| `frontend/src/components/CasePostRunnerView.vue` | CasePostRunnerView |
| `frontend/src/components/CaseTableView.vue` | CaseTableView |
| `frontend/src/components/ChatThreadPanel.vue` | ChatThreadPanel |
| `frontend/src/components/ChunkInspector.vue` | ChunkInspector |
| `frontend/src/components/CompensationCard.vue` | CompensationCard |
| `frontend/src/components/EvalManager.vue` | EvalManager |
| `frontend/src/components/KnowledgeBaseView.vue` | KnowledgeBaseView |
| `frontend/src/components/LaborLawSpecialView.vue` | LaborLawSpecialView |
| `frontend/src/components/LawCaseGraphView.vue` | LawCaseGraphView |
| `frontend/src/components/McpInspector.vue` | McpInspector |
| `frontend/src/components/PasscodeGate.vue` | PasscodeGate |
| `frontend/src/components/RetrievalComparePanel.vue` | RetrievalComparePanel |
| `frontend/src/components/TracePanel.vue` | TracePanel |
| `frontend/src/components/WorkspaceSidebar.vue` | WorkspaceSidebar |
| `frontend/src/composables/useChatHistory.ts` | ChatRecord, ChatThread, useChatHistory |
| `frontend/src/data/pkulawPresets.ts` | PkulawPreset, PKULAW_PRESETS, PKULAW_FIELD_ZH |
| `frontend/src/main.ts` | - |
| `frontend/src/utils/richCitation.ts` | escapeHtml, renderRichText |
| `frontend/src/views/RagWorkspaceView.vue` | RagWorkspaceView |
