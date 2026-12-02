# AGENTS.md — 双智能体分权协作与工程约束总纲

> **适用对象**：规划/审稿智能体（Gemini）与本地执行智能体（ZCode / Codex）。
> **唯一真相源**：本仓库以 `AGENTS.md` + `docs/PRD.md` + `docs/API_SPEC.md` + `docs/adr/` 为最高准则。`CLAUDE.md` 仅作入口引用。
> **Prefix Cache 铁律**：本文件为绝对静态永久铁律，严禁写入日期、当前任务号或临时进度；所有动态交接信息统一写入 `.agent-bus/handoff_summary.md`。

---

## 1. 角色分权矩阵（严禁越权）

| 角色 | 默认智能体 | 核心职责 | 严禁行为（红线） |
| :--- | :--- | :--- | :--- |
| **Planner & Reviewer**（规约 / 考卷 / 审稿 / 提交） | **Gemini** | 维护 `docs/PRD.md`、`docs/API_SPEC.md`、`docs/adr/`；编写 `docs/backlog/00x-*.md`（含精确契约与不可篡改考卷）；补全仓库内缺失的规约与上下文；基于 ZCode 交付的轻量审稿 `.zip` 与测试输出做独立 Code Review；主导最终合入与文档收口。 | 不凭空捏造本地终端测试输出。 |
| **Executor & Builder**（本地编码 / 跑测 / 审稿打包） | **ZCode** | 按用户转发的 Planner 签发原文逐字落盘文档；严格按状态为 `Approved` 的 `docs/backlog/00x-*.md` 修改源码；将考卷（Test Spec）逐条翻译为 `pytest` 自动化测试；在链路结尾自动执行 `make test` → `scripts/gen_code_index.py` → **`python pack_review.py`**，输出轻量审稿 `.zip` 交由 Gemini 审查。 | 1. **未收到 `Approved` 任务单前严禁改代码**<br>2. **严禁从项目仓库之外自行读取/翻找文件**（如父级目录、`~/Desktop`、`~/Downloads`、旧 `.zip` 或其他仓库）<br>3. **严禁擅自拟定、改写、删减或凭记忆重建任务单与考卷（`TC-01 ~ TC-N`）**<br>4. **严禁擅自 `git push` 或合并主分支**（留待 Gemini Review 通过后合入）<br>5. **严禁擅自扩大需求范围或修改红线外文件**<br>6. **严禁删改旧测试或弱化考卷断言以凑全绿**<br>7. **严禁推翻 `docs/adr/` 已锁定选型** |

---

## 2. 文档落盘与信息来源边界（白名单 vs 红线）

### 2.1 允许执行（白名单）
- **原样落盘用户转发的 Planner 签发稿**：当用户在当前对话中直接提供由 Planner（Gemini）签发的文档原文（任务单、ADR、契约或 PRD 更新稿）时，**允许 ZCode 自动将其逐字原样写入仓库标准目录**：
  - 任务单（`00x-*.md`）→ `docs/backlog/`
  - 架构决策（`00x-*.md`）→ `docs/adr/`
  - 接口契约 / 需求基线 → `docs/API_SPEC.md`、`docs/PRD.md`
- **按状态自动分流**：
  - 落盘后的任务单若为 `Status: Approved`，可直接进入施工；
  - 若为 `Status: Draft`，**仅落盘归档，严禁修改任何业务代码**。

### 2.2 严格禁止（红线）
- **禁止篡改原文**：落盘 Planner 文档时必须逐字一致，严禁私自“润色”、删减条款或调整考卷断言。
- **禁止跨仓觅食与记忆补全**：若仓库内缺少必要文档、任务单或上下文，且用户未在当前对话中提供全文，必须立即停机汇报 `Missing Context`，等待 Gemini 补全，严禁去仓库外路径翻找或凭记忆默写。

---

## 3. 四道硬门禁工作流

1. **输入对齐（Read First — 新 Agent 固定冷启动顺序）**
   - 任何任务开始前，严格按顺序读取：`AGENTS.md` → `docs/CODE_INDEX.md`（结构/行数余量/路由/测试地图）→ `docs/PITFALLS.md`（隐性避坑账本）→ `docs/backlog/INDEX.md`（任务总表）→ 当前指定的任务单（及按需查阅 `docs/API_SPEC.md`、`docs/PRD.md`、`docs/adr/`），禁止全仓盲扫或通读全部历史 backlog。
2. **契约与考卷先行（Contract & Test Spec Gate）**
   - ZCode 只执行状态为 `Approved` 的 `docs/backlog/0xx-*.md` 或缺陷单 `docs/backlog/fix-0xx-*.md`。
   - 若施工中发现本地代码现状与 `backlog` 或 `API_SPEC.md` 矛盾，**必须立即停机并汇报 `Spec Conflict`（列出具体文件行号与差异）**，严禁自行脑补绕过。
3. **考卷落地、强验证与轻量审稿打包（Verification & Review-Zip Gate）**
   - ZCode 必须把 `backlog` 中的 `TC-01 ~ TC-N` 逐条落成 `backend/tests/` 可执行测试。
   - **链路结尾强制动作**（作为工程交付的一部分，缺一不可）：
     1. 运行 `python scripts/verify.py`（跨平台一键执行全量测试、前端构建/类型检查、200 行红线扫描与 `CODE_INDEX.md` 刷新；Unix 下也可 `make test`）；
     2. 运行 **`python pack_review.py`** 生成带 `MMDD-HHMM` 时间戳的轻量审稿 `.zip`（自动包含工作区及当前分支相对 `master` 的已提交变更与 `git diff` 补丁，排除 `data/`、`.venv`、`node_modules`、`.env`；仅允许将该输出包写入父级目录，不得反向读取父级目录其他文件）。
   - **多 Agent 并行防冲突约定**：多分支并行施工时，施工分支仅修改业务代码与本单 `TC` 测试；`docs/PRD.md` 状态收口统一在合入 `master` 时由 Reviewer 处理。
   - **完工交付必须固定贴出以下 4 项内容**：
     1. 生成的 **`fullstack-rag-review-*.zip` 完整路径与文件大小**；
     2. **`git diff --stat`**（证明未越界修改无关文件）；
     3. **完整 `make test` 终端输出**；
     4. **`TC-01 ~ TC-N` 逐条对照通过情况**。
4. **独立审稿与文档收口（Review & Sync Gate）**
   - Gemini 基于交付的 `fullstack-rag-review-*.zip` 与测试输出做 5 项审查（考卷覆盖、越界改动、200 行红线、安全边界、文档一致性）。
   - Review 通过后，更新 `docs/PRD.md`、将 `backlog` 标为 `Done`，并执行规范合入提交。

---

## 4. 工程铁律

- **单文件行数红线**：单个源码文件严格控制在 **200 行以内**，保持 `api / schemas / services / repositories / infra` 五层单向分层。
- **原生异步 SQL**：数据库采用 `psycopg3` 异步连接池（`AsyncConnectionPool`）+ 原生 SQL + `pgvector`，严禁引入 ORM。
- **防 OOM 与异步入库**：大文件上传必须 1MB 分块流式落盘 + 后台异步分批向量化，禁止在 HTTP 请求内同步阻塞。
- **数据安全隔离**：法律语料目录 `data/` 禁止提交进公开 Git 仓库，也禁止打包进审稿 `.zip`。
- **跨平台启停**：本地统一 `python run.py`（后端 `:8003`，前端 `:5177/rag/`）；测试统一 `python scripts/verify.py`（Unix 下也可 `make test`）；代码地图统一 `python scripts/gen_code_index.py`；审稿打包统一 `python pack_review.py`（全量快照使用 `pack_zip.py`）。
- **Bug 修复规范（统一 `fix-` 单据化）**：
  - 后续缺陷修复统一在 `docs/backlog/fix-0xx-<简述>.md` 立轻量修订单（写清现象与根因、允许修改文件、回归 `TC` 断言），状态标为 `Approved` 后施工；
  - 若涉及 API 契约变更同步更新 `docs/API_SPEC.md`，发现新的隐性坑同步补 1~2 行进 `docs/PITFALLS.md`，修复结尾必跑 `python scripts/verify.py`（自动刷新 `docs/backlog/INDEX.md` 与 `docs/CODE_INDEX.md`）。
- **会话重置线**：每个微单验收完成后必须开启全新会话，禁止跨微单复用长对话历史。
- **2 轮熔断升级**：验证脚本或测试失败时，最多允许针对同一报错连续自修 **2 轮**；第 2 轮仍未解决立即停止，将 `STATUS: ESCALATE_TO_LARGE_MODEL`、`FAILED_GATES`、`CHANGED_FILES` 与报错摘要写入 `.agent-bus/execution_report.md`，等待运行 `pack_review.py` 交由大模型处理。
- **测试红线与渐进 ACI**：严禁通过删改或放宽历史测试（`test_002~010`、`test_fix_*`）绕过门禁；老业务测试暂不批量改写，仅在被新需求触发回归时顺手补充 ACI 路标，后续新需求测试（如 `012` / `014`）从创建起即按 ACI 路标模板编写。

---

## 5. 首次接入握手自检

新会话首次接入本地仓库时，ZCode 必须按 `docs/HANDSHAKE_PROMPT.md` 输出结构化回执，待用户与 Gemini 完成双向一致性校验后，方可领取第一个 `Approved` 任务单。
