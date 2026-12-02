# 001-拆分超长文件与检索智能体化规划

- **状态**：Done（已拆解为 `001a` 与 `002` 并全部合入）
- **提出日期**：2026-12-01

## 1. 目的与背景
1. 治理历史技术债：`rag_repo.py`（241 行）与 `rag_service.py`（242 行）已超过 `AGENTS.md` 单文件 200 行红线，继续叠加功能会导致维护困难。
2. 升级运行时智能体能力：当前 `fullstack-rag` 仍为单轮固定检索管线，北大法宝 MCP 需手动调用，查不到时缺少自动补查或拒答机制。

## 2. 本次规划方向（建议分两步拆单执行）
### Step A（工程收口，建议先做）
- [ ] 拆分 `backend/src/repositories/rag_repo.py` 为文档/切片读写与多路检索查询两个模块（每文件 `< 200` 行）。
- [ ] 拆分 `backend/src/services/rag_service.py` 为 RRF 融合/引用格式化工具与检索编排服务（每文件 `< 200` 行）。

### Step B（RAG 智能体化，Step A 完成后单独确认再动）
- [ ] 新增低分阈值判断：本地 4 路检索最高分低于阈值时，提供「拒答提示」或「自动触发 `pkulaw_mcp` 补查外部法条/案例」。
- [ ] 补齐多轮追问指代改写（Query Rewrite）与问答流式 SSE 输出。
- [ ] 接入 `eval_service.py` 作为改动前后 Hit Rate 对比门禁。

## 3. 明确不做什么（Non-Goals）
- 不引入 LangChain 或重型 ORM；保持原生 `psycopg3` SQL。
- Step A 期间不改变任何对外 REST 接口入参、出参及检索打分逻辑。

## 4. 输出验证标准（DoD）
- [ ] `make test` 全通过。
- [ ] 所有后端源码文件行数 `<= 200` 行。
- [ ] 运行 `python3 scripts/gen_code_index.py` 刷新 `docs/CODE_INDEX.md`。

## 5. 待用户确认点
- 确认是否先执行 **Step A（纯重构拆分，零业务行为变更）**；
- 确认 Step B 中，本地低分时倾向**“自动调用 MCP 补查”**还是**“先推送确认卡片由人点一下再查外部 MCP”**。
