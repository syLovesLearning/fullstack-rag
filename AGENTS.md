# AGENTS.md — 唯一智能体协作与工程约束总纲

> **所有编程智能体（Codex / ZCode / Claude / Gemini）与开发者共读**。开工前先读本文件与 `docs/CODE_INDEX.md`，严禁全仓盲目扫描源码。

## 1. 四道硬门禁（所有任务必须遵守）

1. **输入对齐（先读再动）**
   - 接到任务后，先读取 `docs/PRD.md`、`docs/API_SPEC.md`、`docs/CODE_INDEX.md` 和 `docs/adr/`，定位目标文件与已锁定决策。
   - **禁止**未经允许推翻 `docs/adr/` 中已锁定的技术选型（除非满足其中的「失效/重评条件」并获用户确认）。
2. **先确认后写码（Planning & Contract Gate）**
   - **严禁直接修改业务代码**。接到需求后，必须先按 `docs/backlog/_TEMPLATE.md` 输出一份简明《任务确认单》（说明：目的、会做什么、动哪几个文件、明确不改什么、怎么验证）。
   - 等待用户明确回复“确认/执行”后，若涉及接口或数据结构变更，**先更新 `docs/API_SPEC.md`**，再改前后端代码。
3. **输出强验证（Verification Gate）**
   - 改完代码后，必须实际运行对应验证命令并贴出真实终端输出：
     - 后端测试：`make test`（或 `cd backend && PYTHONPATH=. pytest -q`）
     - 改动范围核对：`git diff --stat`（确认无越界修改无关文件）
     - 若涉及检索策略或切片改动，需说明对评测集（`eval`）命中率的影响。
4. **文档同步收口（Sync Gate）**
   - 任务验收通过后，收工前必须同步更新：
     - 若新增/变更系统能力，原地更新 `docs/PRD.md`；
     - 若新增/重命名文件或导出符号，运行 `python3 scripts/gen_code_index.py` 刷新 `docs/CODE_INDEX.md`；
     - 将对应 `docs/backlog/` 状态标记为 `Done`。

## 2. 工程铁律

- **单文件行数红线**：单个源码文件严格控制在 **200 行以内**，保持 `api / schemas / services / repositories / infra` 五层清晰职责。
- **显式异步 SQL**：数据库使用 `psycopg3` 异步连接池（`AsyncConnectionPool`）+ 原生 SQL + `pgvector`，严禁引入重型 ORM。
- **防 OOM 与异步入库**：大文件上传必须走流式分块落盘 + 后台异步分批向量化，禁止在 HTTP 请求内同步阻塞解析或整包读入内存。
- **跨平台启动**：本地统一通过根目录 `python3 run.py` 启动（后端 `:8003`，前端 `:5177/rag/`），生产打包通过 `python3 build.py`。

## 3. 文档目录约定

- `docs/PRD.md`：唯一活体功能需求基线（当前为 V0 基准，原地更新）。
- `docs/API_SPEC.md`：前后端与外部工具唯一 REST 接口契约（契约先行）。
- `docs/CODE_INDEX.md`：AST 自动代码地图（脚本生成，**禁止手改**）。
- `docs/backlog/`：每次需求开工前的增量确认单。
- `docs/adr/`：已拍板的关键技术决策与失效条件。
