# 004-法条→案例关联图谱与裁判逻辑下钻页面

- **状态**：Done（已由 Gemini 完成编码、单测、200 行红线校验与增量包 `fullstack-rag-v2.zip` 交付）
- **提出日期**：2026-12-01
- **责任分工**：规约 / 考卷 / Code Review / 合入 = Gemini ｜ 编码 / 单测 / 跑测 / `pack_review.py` 交付 = ZCode

---

## 1. 目标与背景（Why）
当前系统中 `law_linker.py` 与 `rag_documents.case_detail` 已经沉淀了丰富的实体法条与裁判案例关联数据，但前端页面仅在问答结果 JSON 里零散展示 `linked_articles`，用户无法直观看到“某条实体法条高频关联了哪些案例、胜败倾向分布如何、具体裁判逻辑是什么”。

本单在**不引入图数据库（Neo4j）与重型前端图谱库**的前提下，构建纯原生 SVG + Vue 3 的「法条 → 案例关联图谱」视图，支持点击节点下钻查看简要裁判逻辑，并一键跳转回问答工作台。

---

## 2. 契约与架构设计（Contract — ZCode 必须逐字对齐并同步 `docs/API_SPEC.md`）

### 2.1 后端接口与聚合逻辑（严守单文件 `<= 200` 行）
- **路由挂载**：在 `backend/src/api/cases.py`（当前 95 行；勿改已达 194 行的 `api/rag.py`）新增：
  - `GET /api/v1/rag/law-graph?limit_laws=12&limit_cases=20`（需登录鉴权 `get_current_auth`）
- **聚合服务**：新增 `backend/src/services/law_graph_service.py`（`<= 200` 行）：
  - 读取 `rag_documents` 中 `status = 'READY'` 且含 `case_detail`（或 `favor_party`）的案例文档（在 `RagRepo` 新增轻量只读查询 `list_ready_case_docs()`，或复用 `list_documents()`）；
  - 使用 `law_linker.extract_substantive_articles` 对每篇案例的 `case_detail`（优先 `claim_items[].citation`）与 `outcomes` 提取归一化实体法条锚点（自动屏蔽民诉法等程序法噪声），去重建立 `law_id -> case_ids` 双向映射；
  - 返回 `LawGraphResponse`（定义于 `backend/src/schemas/law_graph.py`，防止 `schemas/rag.py` 超 200 行）：
    - `laws`: `list[LawNode]`（`law_id`, `law_name`, `article`, `label`, `case_count`, `favor_stats: {employee, employer, partial, unknown}`），按 `case_count` 降序截断至 `limit_laws`；
    - `cases`: `list[CaseNode]`（`doc_id`, `file_name`, `favor_party`, `favor_reason`, `claims`, `outcomes`, `claim_items`, `linked_law_ids`），仅包含与上述 `laws` 关联的去重案例（每条法条最多挂 `limit_cases` 篇）；
    - `edges`: `list[LawCaseEdge]`（`law_id`, `doc_id`, `citations: list[str]`）。

### 2.2 前端交互视图（严守单文件 `<= 200` 行）
- **新增 API 客户端**：`frontend/src/api/lawGraphClient.ts`（勿往已 177 行的 `ragClient.ts` 堆砌），封装 `fetchLawGraph(token, limitLaws?, limitCases?)`。
- **新增图谱组件**：`frontend/src/components/LawCaseGraphView.vue`（`<= 200` 行）：
  - **三栏联动 + 原生 SVG 连线**：
    - **左栏（高频法条节点）**：展示法条名称+条号、关联案例数及胜败倾向色条（偏劳动者绿 / 偏单位红 / 部分支持黄），支持关键词过滤与点击选中；
    - **中栏（SVG 关系图与案例节点）**：选中某条法条后，原生 `<svg>` 动态绘制该法条到关联案例节点的贝塞尔连线，并支持按胜败倾向筛选案例节点；
    - **右栏（裁判逻辑简要抽屉）**：点击任意案例节点后展示：`favor_party` 结论、`favor_reason`、`claim_items`（诉求 → 关键事实 → 适用法条 → 判项），并提供**「带此法条去问答」**按钮（emit 跳转至 `hit` 页签并预填问题）。
- **导航接入**：在 `frontend/src/views/RagWorkspaceView.vue`（当前 191 行，仅允许最小化新增 `graph` 导航项与 `<LawCaseGraphView>` 挂载，保持 `<= 200` 行）。

---

## 3. 改动范围与红线（Scope & Non-Goals）
- **允许新增**：
  - `backend/src/schemas/law_graph.py`
  - `backend/src/services/law_graph_service.py`
  - `backend/tests/test_law_graph_004.py`
  - `frontend/src/api/lawGraphClient.ts`
  - `frontend/src/components/LawCaseGraphView.vue`
- **允许修改**：
  - `backend/src/api/cases.py`
  - `frontend/src/views/RagWorkspaceView.vue`
  - `docs/API_SPEC.md`、`docs/CODE_INDEX.md`
- **严禁触碰的红线**：
  - 严禁修改 `init_db.sql`、引入 Neo4j 或在 `frontend/package.json` 新增重型图谱依赖（如 echarts / @antv/g6）；
  - 严禁修改 `backend/src/api/rag.py` 及已有测试断言；
  - 所有源码文件（含新增 Vue/TS/Py）必须 `<= 200` 行；严禁执行 `git push`。

---

## 4. 不可篡改的考卷（Test Spec — 放行后落入 `backend/tests/test_law_graph_004.py`）

| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） |
| :--- | :--- | :--- | :--- |
| TC-01 | 实体法条提取与噪声屏蔽 | 构造 2 篇 Mock 案例：一篇引用《劳动合同法》第47条与《民事诉讼法》第64条，另一篇引用《劳动合同法》第四十七条 | 归一化合并为同一个 `LawNode`（`case_count == 2`），且《民事诉讼法》被屏蔽不出现在 `laws` 中 |
| TC-02 | 胜败统计与边对齐 | 构造 1 篇 `employee`、1 篇 `employer` 关联同一法条 | `favor_stats == {"employee": 1, "employer": 1, "partial": 0, "unknown": 0}`，`edges` 数量与 `cases` 数量准确对应 |
| TC-03 | 参数边界与鉴权 | ① 未登录请求 `GET /api/v1/rag/law-graph`；② 传 `limit_laws=0` 或 `limit_laws=100` | 未登录返回 `401`；参数越界返回 `422`；正常登录返回 `200` 且结构符合 `LawGraphResponse` |
| TC-04 | 空库与无抽取兜底 | `rag_documents` 为空或所有案例 `case_detail` 为 `{}` | 返回 `200`，`laws=[]`、`cases=[]`、`edges=[]`，不报 `500` |
| TC-05 | 200 行红线 & 前端构建 | 扫描 `backend/src/**/*.py` 与新增前端文件行数；运行 `make test` 与 `npm run build` | 全仓后端 `<= 200` 行、`LawCaseGraphView.vue <= 200` 行、`make test` 全绿、前端构建 0 error |

---

## 5. ZCode 施工交付清单（放行后执行）
- [ ] `make test` 与前端 `npm run build` 真实终端输出
- [ ] `wc -l` 确认所有改动/新增文件均 `<= 200` 行
- [ ] 已更新 `docs/API_SPEC.md` 并运行 `python scripts/gen_code_index.py`
- [ ] 已执行 `python pack_review.py` 生成轻量审稿 `.zip` 包并贴出路径与大小
- [ ] 严禁 `git push` 或擅自合并 `master`
