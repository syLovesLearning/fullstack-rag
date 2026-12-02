# Fullstack RAG — 功能需求基准文档（V0）

- **基准版本**：V0（全量代码逆向盘点基线，作为后续“文档先行”迭代的唯一活体真相源）
- **基线日期**：2026-12-01
- **代码规模**：后端 22 个业务模块（23 个 REST 接口，35 个单元测试）；前端 14 个源码文件（10 个核心业务视图/组件）；5 个语料/评测离线脚本 + 5 个跨平台工程脚本
- **维护约定**：本文件原地迭代更新，永远反映系统当前真实能力；新增/变更功能前先在 `docs/backlog/` 立确认单并先更新 `docs/API_SPEC.md`，验收后同步回本文件。

---

## 1. 产品定位与核心目标

`fullstack-rag` 是一个面向**中文劳动法合规与司法案例检索**场景的本地全栈 RAG 平台，核心解决三类问题：

1. **大文件入库稳定性**：避免 PDF/Word/长文书上传和向量化过程中的 OOM 与 HTTP 阻塞。
2. **法律场景检索精度**：传统纯向量检索易混淆法条编号、混入民事诉讼法等程序法噪声，且难以把“实体法条”与“引用该法条的裁判案例”关联召回。
3. **质量可观测与可回归**：将切块质量、多路召回过程、外部官方库（北大法宝 MCP）对照以及评测集命中率全部可视化、自动化，杜绝“凭感觉调参”。

---

## 2. 系统架构与核心数据流

```mermaid
flowchart LR
  subgraph FE["前端 · Vue 3 + TypeScript + Vite (:5177/rag/)"]
    W["RagWorkspaceView\n(双路问答 / 案例台账 / 切片检视 / 评测门禁)"]
    SP["LaborLawSpecialView / McpInspector / CasePostRunnerView"]
  end

  subgraph BE["后端 · FastAPI (:8003) · 五层分层"]
    API["api/ (auth · rag · cases · eval)"]
    SVC["services/ (IngestService · RagService · EvalService)"]
    INFRA["infra/ (embeddings · tokenizer · law_linker · pkulaw_mcp)"]
    REPO["repositories/ (psycopg3 原生异步 SQL)"]
    API --> SVC --> REPO
    SVC --> INFRA
  end

  subgraph DATA["数据与外部服务"]
    PG[("PostgreSQL\npgvector HNSW + GIN tsvector")]
    LLM["LLM / Embedding\n(智谱 / 本地 Ollama Qwen3-Embedding)"]
    MCP["北大法宝 MCP\n(Streamable HTTP)"]
  end

  FE -->|REST + JWT| API
  REPO --> PG
  INFRA --> LLM
  INFRA --> MCP
```

---

## 3. 数据模型总览（`backend/scripts/init_db.sql`）

| 表名 | 核心字段与索引 | 业务职责 |
| :--- | :--- | :--- |
| `users` | `id`、`username`、`password_hash`、`role`（`admin`/`user`/`readonly`）、`groups`、`is_active` | 用户账号、角色权限与部门分组隔离 |
| `rag_documents` | `id`、`file_name`、`file_hash`（唯一去重）、`status`（`PENDING`/`PROCESSING`/`READY`/`FAILED`）、`total_chunks`/`processed_chunks`、`claims`/`outcomes`/`favor_party`/`favor_reason`/`case_detail`（JSONB） | 文档主表、异步入库进度追踪与劳动法案例结构化抽取台账 |
| `rag_chunks` | `id`、`doc_id`、`chunk_index`、`content`、`tsv`（GIN 索引）、`embedding`（`vector(1024)` HNSW 余弦索引） | 结构化文本切片与双路检索引擎存储 |
| `rag_eval_cases` | `id`、`question`、`expected_keyword`、`expected_answer`、`source_doc_id`、`source_chunk_idx`、`category`、`last_hit`/`last_rank`/`last_score` | 黄金测试集与最近一次批量评测回归结果 |

---

## 4. V0 全量功能清单（Functional Baseline）

### FR-01：鉴权、门禁与角色权限

- **对应模块**：`backend/src/api/auth.py`、`repositories/user_repo.py`、`frontend/src/App.vue`、`PasscodeGate.vue`。
- **现状能力**：
  - 支持 `GET /auth/mode` 动态判断运行模式：`dev` 模式自动免密登录；非 `dev` 模式强制弹出 `PasscodeGate` 密钥门禁。
  - 支持开发一键登录（`/dev-login`）、密钥登录（`/passcode-login`）、正式注册与登录（`/register`、`/login`，PBKDF2 密码哈希）、身份查询（`/me`）。
  - 写操作保护（`require_writable`）：`readonly` 角色禁止上传/删除文档、禁止把 MCP 抓取结果入库、禁止重抽案例和增删改评测集。

### FR-02：大文件防 OOM 流式上传与结构化入库

- **对应模块**：`backend/src/api/rag.py`、`services/ingest_service.py`、`infra/embeddings.py`、`frontend/src/components/ChunkInspector.vue`。
- **现状能力**：
  - 前端 `FormData` 上传，后端 1MB 分块流式落盘并实时计算 SHA-256 哈希，重复文件直接复用去重。
  - 后台 `BackgroundTasks` 异步流式解析（支持 PDF、DOCX、TXT、MD、CSV、JSON 与代码文件），不阻塞 HTTP 请求。
  - 针对 Markdown 支持 Frontmatter 元数据解析与 `## / ###` 章节路径保留切片，其余文件由 `SentenceSplitter` 按 `chunk_size` / `chunk_overlap` 分块。
  - 分批向量化（支持 `mock` 本地确定性哈希向量与 `openai` 兼容接口如本地 Ollama / 智谱，带 429/503 指数退避重试）写入 `rag_chunks`，同步生成 `tsvector` 索引。
  - 前端轮询入库进度，提供「切片检视器（`ChunkInspector`）」查看每篇文档的实际分块内容与编号。

### FR-03：四路融合检索、Trace 透视与溯源问答

- **对应模块**：`backend/src/services/rag_service.py`、`repositories/rag_repo.py`、`infra/tokenizer.py`、`infra/law_linker.py`、`RetrievalComparePanel.vue`、`TracePanel.vue`。
- **现状能力**：
  - 支持 `hybrid`（混合）/ `vector`（纯向量）/ `bm25`（纯全文）三种检索模式，支持按指定 `doc_ids` 范围过滤及调节 `top_k`、`law_boost_weight`。
  - **四路召回 + RRF 融合**：
    1. `pgvector` 余弦距离语义召回；
    2. PostgreSQL `tsvector` 中文单字+双字滑窗 BM25 召回；
    3. 独立实体法条通道（优先召回 `L*` 或 `[法条:` 法律规范切片）；
    4. **法条 → 案例关联加权（`law_linker.py`）**：自动识别实体劳动法条并归一化中文/阿拉伯条号（自动屏蔽民事诉讼法、诉讼费交纳办法等程序法噪声），反查引用该法条的案例并叠加权重。
  - 支持两种回答模式：`retrieve_only`（纯检索溯源拼接）与 `llm`（结合召回上下文生成综合解答）。
  - 每次检索与问答返回完整 `TraceStep`（每步名称、耗时与命中数）以及带法名、条号、文件名、片段号和原文摘录的引用清单。
  - **Agentic 增强（backlog 002）**：已支持多轮指代词追问的查询改写（离线规则降级 / 真实 LLM）、基于最高 `vector_score`（而非 RRF 融合分）的低分拒答护栏（`min_score`，默认关闭以兼容旧调用），以及本地低分且未显式开启 MCP 时自动触发北大法宝 MCP 补查（`auto_mcp_fallback`，命中即解除拒答并将法条并入回答上下文）。
  - **跨平台 BM25 与 Rerank 精排（backlog 003）**：中文 BM25 入库 `tsv` 与查询 `tsquery` 统一经 `encode_bm25_tokens` 编码为纯 ASCII 词元（中文单字/双字词→`z`+hex），使 PostgreSQL `simple` 配置在 macOS / Windows / Linux 任意 libc locale 下命中一致，修复 macOS PG17 把汉字归类为 blank 致中文 0 命中的陷阱；存量切片由 `backend/scripts/rebuild_bm25_tsv.py` 幂等回填。另新增可选 `RerankService` 精排层（`enable_rerank`，默认关闭）：融合后保留 `max(top_k*2,10)` 候选调用兼容 `POST /rerank` 的精排服务，未配置或接口 500/超时时安全降级为本地「查询词面覆盖率 + 实体法条锚点」重排，并写入 `4.5_rerank` Trace。

### FR-04：北大法宝 MCP 接入与双端对照调试

- **对应模块**：`backend/src/infra/pkulaw_mcp.py`、`api/rag.py`、`McpInspector.vue`、`CasePostRunnerView.vue`、`RetrievalComparePanel.vue`、`data/pkulawPresets.ts`。
- **现状能力**：
  - 实现兼容 Postman 的 Streamable HTTP MCP 客户端，自动解析 SSE 与 JSON 双格式响应，并格式化法条原文或裁判文书结构化字段（本院认为、裁判结果、法律依据、案情摘要）。
  - 提供 `GET /rag/pkulaw/status` 状态检查、`POST /rag/mcp/post` 通用直连（支持 `ingest_to_rag=true` 一键转 Markdown 写入本地知识库）与 `POST /rag/mcp/fetch` 封装抓取接口。
  - 前端提供三大对照工具：`RetrievalComparePanel`（本地融合命中 vs 北大法宝官方检索并排对照）、`McpInspector`（法条/通用 MCP 调试）与 `CasePostRunnerView`（司法案例关键词检索）。

### FR-05：劳动法案例结构化台账与专项分析台

- **对应模块**：`backend/src/api/cases.py`、`CaseTableView.vue`、`LaborLawSpecialView.vue`。
- **现状能力**：
  - 通过 `POST /rag/documents/{doc_id}/reextract` 调用 LLM 将裁判文书抽成严格 JSON 结构：发起方（`initiator`）、逐项诉求-关键事实-适用法条-判项链（`claim_items`）、胜败倾向（`favor_party` / `favor_reason`）、违法主体与行为（`illegal_party` / `illegal_acts`）、仲裁诉讼周期与受理费。
  - 前端「案例台账总览（`CaseTableView`）」支持按胜败倾向（偏劳动者 / 偏单位 / 部分支持）筛选、展示明细与单条重试抽取；「劳动法/裁员实务专项对照台（`LaborLawSpecialView`）」提供专项问答与分析视图。

### FR-06：测试集维护与批量命中率评测门禁

- **对应模块**：`backend/src/api/eval.py`、`services/eval_service.py`、`repositories/eval_repo.py`、`EvalManager.vue`。
- **现状能力**：
  - 完整支持评测用例 CRUD（`GET/POST/PUT/DELETE /rag/eval/cases`）。
  - 支持基于已有文档切片自动生成测试题（`POST /rag/eval/generate`，提供本地规则提取与 LLM 出题双模式）。
  - 支持一键批量运行召回评测（`POST /rag/eval/run`），回写每条用例的 `last_hit`、`last_rank`、`last_score` 作为后续调优的客观回归门禁。

### FR-07：离线语料脚本与跨平台工程运维

- **语料与评测离线脚本（`backend/scripts/`）**：
  - `collect_corpus.py`：批量从北大法宝 MCP 抓取裁员主题法条/案例；
  - `extract_case_outcomes.py`：批量调用大模型抽取案例结果并回写 Markdown Frontmatter；
  - `ingest_dir.py`：将本地清洗目录（`clean/cases`、`clean/laws`）批量向量化写入 Postgres；
  - `seed_eval_cases.py` / `seed_eval_cases_caiyuan.py`：幂等写入劳动争议仲裁法与裁员主题评测种子题。
- **跨平台启停、同步与部署（根目录 & `deploy/`）**：
  - `run.py` / `Makefile`：跨平台一键环境检查、建表迁移与并发拉起后端（`:8003`）与前端（`:5177/rag/`）；
  - `build.py` + `deploy/`（Nginx + systemd + `server_deploy.sh`）+ `getLogs.py`：一键构建 `/rag/` 生产包、部署与远程拉日志；
  - `pack_zip.py` / `sync_zip.py`：版本快照打包与安全增量同步。


### FR-08：法条→案例关联图谱、完整法条正文与前端性能/Trace 历史升级（004 / 005）

- **对应模块**：`backend/src/services/law_graph_service.py`、`backend/src/repositories/rag_search_repo.py`、`frontend/src/components/LawCaseGraphView.vue`、`KnowledgeBaseView.vue`、`TracePanel.vue`、`composables/useChatHistory.ts`。
- **现状能力**：
  - 提供纯原生 SVG + Vue 3 三栏联动「法条→案例关联图谱」，自动屏蔽程序法噪声、统计胜败倾向分布，并反查知识库已入库法条切片展示完整法条正文与来源出处。
  - 前端子视图采用 `defineAsyncComponent` 懒加载，本地知识库收拢为独立分页菜单（支持服务端分页、关键词与类型过滤），案例台账接入分页与关键词过滤。
  - 升级全链路 Trace 诊断面板（总耗时占比条、改写/拒答/降级摘要、一键复制 JSON），并支持多轮会话与 Trace 历史持久化回放及自动携带上下文触发多轮指代改写。

### FR-09：多会话线程对话流、PG 持久化与富文本引用下钻（006 / 012）

- **对应模块**：`backend/src/api/chat.py`、`repositories/chat_repo.py`、`schemas/chat.py`、`frontend/src/api/chatClient.ts`、`composables/useChatHistory.ts`、`components/ChatThreadPanel.vue`、`utils/richCitation.ts`、`views/RagWorkspaceView.vue`。
- **现状能力**：
  - 「双路问答 & Trace」页签由单次覆写卡升级为多会话线程对话流：支持新建/切换/删除线程、自动用首条提问命名、删除到空自动补默认会话；持久化至 PostgreSQL（`chat_threads` / `chat_messages`，按 `user_id` 严格隔离），并保留 `localStorage`（`fullstack_rag_threads_v1` / 兼容迁移 `fullstack_rag_chat_history_v1`）作为离线缓存与降级。
  - 上下文只取当前活跃线程最近 3 轮（最多 6 条 `{role, content}`），杜绝跨话题上下文串味。
  - 助手回答以轻量安全富文本渲染（`###` 标题、`**加粗**`、`[n]` 可点击引用角标），先整体 HTML 转义防 XSS、不引入重型 Markdown 库；对话流最新轮次紧贴顶部输入框置顶，点击 `[n]` 角标可自动切换该轮次来源并平滑滚动高亮对应切片，每条回复含「查看本轮 Trace」折叠胶囊。

### FR-10：相邻切片扩窗与多轮案情槽位记忆（007）

- **对应模块**：`backend/src/repositories/rag_search_repo.py`、`backend/src/services/rag_context_builder.py`、`backend/src/services/rag_service.py`、`backend/src/services/rag_agent_helpers.py`。
- **现状能力**：
  - `AskRequest.enable_context_window=true` 时，单条 SQL 批量拉取命中切片的前后相邻块（忽略负索引），拼接前块末尾 220 字 + 当前块 + 后块开头 220 字写入 `SourceChunk.context_text` 送入 LLM，同时保留原 `content` 供前端溯源。
  - 自动从多轮 `history` 与当前提问累积提取 `tenure`、`salary`、`termination_reason`、`evidence` 写入 `RetrieveResponse.case_slots`，并在生成阶段注入 `[已确认案情背景]` 前缀。

### FR-11：SSE 流式问答与上下文忠实度校验（008）

- **对应模块**：`backend/src/services/rag_stream_service.py`、`backend/src/api/rag.py`、`backend/src/services/eval_service.py`、`frontend/src/api/ragStreamClient.ts`、`frontend/src/views/RagWorkspaceView.vue`。
- **现状能力**：
  - 提供 `POST /api/v1/rag/ask/stream` SSE 接口，先秒推 `retrieval` 帧（含完整 Trace 与命中片段），再逐字推送 `delta` 增量，最后推送 `done`（含总耗时与生成 Trace）。
  - 前端「RAG 问答」按钮接入 `streamAskQuestion()` 实现检索秒出与打字机流式输出（发送即乐观上屏加载态，检索返回立即回显命中片段数与首包状态提示，气泡底部展示 `改写 · 检索 · 首字(TTFT) · 总计` 实时耗时时间线）。
  - `EvalService.check_faithfulness()` 支持校验回答中的 `[n]` 引用角标越界与实体法条幻觉。

### FR-12：Agentic 控制台闭环与确定性劳动法赔偿试算器（009 / 010）

- **对应模块**：`backend/src/schemas/compensation.py`、`backend/src/services/compensation_service.py`、`backend/src/api/cases.py`、`frontend/src/components/CompensationCard.vue`、`frontend/src/components/WorkspaceSidebar.vue`。
- **现状能力**：
  - 工作台工具栏完整透出 `相邻扩窗`、`低分阈值`、`MCP兜底` 控制及 `case_slots` 徽章，测试集支持持久化 `context_history` 与批量校验忠实度（`?with_faithfulness=true`）。
  - 提供零 LLM 的纯规则赔偿试算引擎（`POST /api/v1/rag/compensation/estimate`）与前端联动试算卡片，自动回填 `case_slots` 并确定性核算 `N / N+1 / 2N`、未签劳动合同双倍差额及 3 倍社平封顶。

---

## 5. V0 质量基线与已知技术债

### 5.1 测试基线（共 35 个测试函数）
- `backend/tests/test_unit_core.py`（18 个）：分词、法条锚点提取、RRF 等核心单测；
- `backend/tests/test_api_routes.py`（9 个）：核心路由与权限校验；
- `backend/tests/test_repo_db.py`（6 个）：数据仓库层验证；
- `backend/tests/test_api_smoke.py`（2 个）：应用健康与冒烟检查。

### 5.2 已知技术债（后续按 `docs/backlog/` 逐项收敛）
1. **代码行数红线**：全仓已通过 `test_006` / `test_007` / `test_008` 门禁收敛至 `<= 200` 行（`rag_service.py <= 185` 行），后续迭代继续严守该红线。
2. **前后端闭环与忠实度落库待补齐（已立项至 `docs/backlog/009-agentic-ui-controls-and-faithfulness-evals.md`）**：工作台尚未透出 002/007 的 `enable_context_window`、`min_score`、`auto_mcp_fallback` 与 `case_slots`；`rag_eval_cases` 尚未持久化 `context_history` 与 `last_faithful`。
3. **生产配置加固**：`config.py` 默认 `env="dev"` 且内置默认 `resume_access_key`，后续建议对齐 fail-closed 模式、32 字节以上 JWT 密钥、登录限流及 `users.groups` / `owner_id` 行级数据隔离。

---

## 6. 后续演进路线图（Roadmap）

1. **009（Draft · 方向 A）**：002 / 007 / 008 前后端闭环与忠实度评测门禁落地（工作台参数开关 + `case_slots` 展示 + 扩窗原文折叠 + `rag_eval_cases` 忠实度与多轮上下文落库）。
2. **010（Draft · 方向 B-1）**：确定性劳动法赔偿试算器（纯规则计算 `N / N+1 / 2N`、未签合同双倍工资差额与 3 倍社平封顶，独立接口 + 前端试算卡片，零库表变更）。
3. **011（规划 · 方向 B-2）**：多轮会话线程 PostgreSQL 持久化（`chat_threads` / `chat_messages` 表与服务端同步，替代纯 `localStorage`）。
4. **规划候选方向 C（多租户与生产安全）**：`owner_id` / `groups` 检索隔离、生产环境 fail-closed 配置校验与接口限流。
