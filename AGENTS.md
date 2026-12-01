# AGENTS.md — 双智能体分权协作与工程约束总纲

> **适用对象**：规划/审稿智能体（Gemini）与本地执行智能体（ZCode / Codex）。
> **唯一真相源**：本仓库以 `AGENTS.md` + `docs/PRD.md` + `docs/API_SPEC.md` + `docs/adr/` 为最高准则。`CLAUDE.md` 仅作入口引用。

---

## 1. 角色分权矩阵（严禁越权）

| 角色 | 默认智能体 | 核心职责 | 严禁行为（红线） |
| :--- | :--- | :--- | :--- |
| **Planner & Reviewer**（规约 / 考卷 / 审稿 / 提交） | **Gemini** | 维护 `docs/PRD.md`、`docs/API_SPEC.md`、`docs/adr/`；编写 `docs/backlog/00x-*.md`（含精确契约与不可篡改考卷）；审查 `git diff` 做独立 Code Review；主导 `git commit` 与文档收口。 | 不凭空捏造本地终端测试输出。 |
| **Executor & Builder**（本地编码 / 跑测） | **ZCode** | 严格按状态为 `Approved` 的 `docs/backlog/00x-*.md` 修改源码；将考卷（Test Spec）逐条翻译为 `pytest` 自动化测试；在本地运行 `make test` 与 `scripts/gen_code_index.py` 并提交证据。 | 1. **未收到 `Approved` 任务单前严禁改代码**<br>2. **严禁执行 `git commit` / `git push`**（留待 Gemini Review 后统一提交）<br>3. **严禁擅自扩大需求范围或修改红线外文件**<br>4. **严禁删改旧测试或弱化考卷断言以凑全绿**<br>5. **严禁推翻 `docs/adr/` 已锁定选型** |

---

## 2. 四道硬门禁工作流

1. **输入对齐（Read First）**
   - 任何任务开始前，必须先读取 `AGENTS.md`、`docs/PRD.md`、`docs/API_SPEC.md`、`docs/CODE_INDEX.md` 与 `docs/adr/`，禁止全仓盲扫。
2. **契约与考卷先行（Contract & Test Spec Gate）**
   - ZCode 只执行状态为 `Approved` 的 `docs/backlog/00x-*.md`。
   - 若施工中发现本地代码现状与 `backlog` 或 `API_SPEC.md` 矛盾，**必须立即停机并汇报 `Spec Conflict`（列出具体文件行号与差异）**，严禁自行脑补绕过。
3. **考卷落地与强验证（Verification Gate）**
   - ZCode 必须把 `backlog` 中的 `TC-01 ~ TC-N` 逐条落成 `backend/tests/` 可执行测试。
   - 完工交付必须原样贴出：**① `git diff --stat` ② 完整 `make test` 终端输出 ③ 逐条对应 `TC-01 ~ TC-N` 的验证结果**。
4. **独立审稿与文档收口（Review & Sync Gate）**
   - Gemini 基于 `git diff` 与测试输出做 5 项审查（考卷覆盖、越界改动、200 行红线、安全边界、文档一致性）。
   - Review 通过后，由 Gemini（或按 Gemini 指示）更新 `docs/PRD.md`、刷新 `docs/CODE_INDEX.md`、将 `backlog` 标为 `Done` 并执行规范 `git commit`。

---

## 3. 工程铁律

- **单文件行数红线**：单个源码文件严格控制在 **200 行以内**，保持 `api / schemas / services / repositories / infra` 五层单向分层。
- **原生异步 SQL**：数据库采用 `psycopg3` 异步连接池（`AsyncConnectionPool`）+ 原生 SQL + `pgvector`，严禁引入 ORM。
- **防 OOM 与异步入库**：大文件上传必须 1MB 分块流式落盘 + 后台异步分批向量化，禁止在 HTTP 请求内同步阻塞。
- **跨平台启停**：本地统一 `python3 run.py`（后端 `:8003`，前端 `:5177/rag/`）；测试统一 `make test`；代码地图统一 `python3 scripts/gen_code_index.py`。

---

## 4. 首次接入握手自检

新会话首次接入本地仓库时，ZCode 必须按 `docs/HANDSHAKE_PROMPT.md` 输出结构化回执，待用户与 Gemini 完成双向一致性校验后，方可领取第一个 `Approved` 任务单。
