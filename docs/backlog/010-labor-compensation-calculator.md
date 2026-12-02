# 010-labor-compensation-calculator

- **状态**：Done（已完成前后端实现、`TC-01 ~ TC-06` 考卷落地、`verify.py` 全量回归与合入 `master`）
- **提出日期**：2026-12-01
- **拆分说明**：原规划「方向 B」拆分为两个独立小单——**本单 `010` 仅实现确定性赔偿试算器（纯计算 + 独立接口 + 独立卡片，不改数据库）**；会话线程 PostgreSQL 持久化后置至 `011`。
- **责任分工**：规约 / 考卷 / Code Review = Gemini ｜ 编码 / 单测 / 跑测 / `pack_review.py` 交付 = DeepSeek Flash / ZCode

## 1. 目标与背景（Why）
大模型不擅长稳定做 `N / N+1 / 2N` 与折算工龄的数值运算。本单基于 `007` 已提取的 `case_slots`（`tenure`、`salary`、`termination_reason`、`evidence`），新增**纯规则确定性赔偿试算引擎**与前端交互卡片，让数字计算 100% 可预测、可审计且附带法定条款依据。

## 2. 精确契约与实现指令（逐文件给出签名，严禁超 200 行）

### 2.1 新建 Schema：`backend/src/schemas/compensation.py`（`<= 60` 行，不修改 `schemas/rag.py`）
- `CompensationRequest(BaseModel)`:
  - `tenure_text: str = ""`（如 `"3年"`、`"2年3个月"`、`"5个月"`）
  - `salary_text: str = ""`（如 `"8000"`、`"8k"`、`"1.5万"`）
  - `termination_reason: str = ""`（如 `"违法辞退"`、`"协商解除"`、`"裁员"`、`"未签劳动合同"`）
  - `months_worked: float | None = Field(default=None, ge=0, le=600)`（可选直接传月数，优先于 `tenure_text`）
  - `monthly_salary: float | None = Field(default=None, ge=0, le=1000000)`（可选直接传元，优先于 `salary_text`）
  - `without_notice: bool = False`（是否未提前 30 日通知，用于 `N+1` 代通知金）
  - `local_avg_salary: float | None = Field(default=None, gt=0)`（可选当地社平工资，用于计算 3 倍封顶）
- `CompensationResult(BaseModel)`:
  - `parsed_months: float`
  - `parsed_salary: float`
  - `n_years: float`（法定折算年限：`< 6` 个月计 `0.5`，`>= 6` 个月计 `1.0`，`0` 个月为 `0.0`）
  - `multiplier: float`（`2.0` 违法解除 / `1.0` 合法补偿 / `0.0` 无法判定）
  - `notice_pay: float`（代通知金：`1 * 计发基数` 或 `0.0`）
  - `capped: bool`（是否触发 3 倍社平封顶）
  - `capped_salary: float`（实际用于计算的月薪基数）
  - `capped_years: float`（触发 3 倍封顶时 `n_years` 封顶为 `12.0`）
  - `total_amount: float`（保留 2 位小数）
  - `formula: str`（人类可读公式，如 `"2 × 3.0年 × 8000.0元 = 48000.0元"`）
  - `legal_basis: list[str]`（对应法条依据列表）
  - `notes: list[str]`（风险提示，如未传社平工资时的说明）

### 2.2 新建纯规则服务：`backend/src/services/compensation_service.py`（`<= 140` 行，禁止调 LLM）
必须实现以下纯函数（无 IO、无外部依赖）：
1. `parse_tenure_months(text: str) -> float`：
   - `"3年"` -> `36.0`；`"2年3个月"` / `"2年零3月"` -> `27.0`；`"5个月"` / `"5月"` -> `5.0`；`"1.5年"` -> `18.0`；无法解析返回 `0.0`。
2. `parse_salary_yuan(text: str) -> float`：
   - `"8000"` / `"8000元"` -> `8000.0`；`"8k"` / `"8K"` -> `8000.0`；`"1.5万"` -> `15000.0`；无法解析返回 `0.0`。
3. `calc_n_years(months: float) -> float`：
   - `months <= 0` 返回 `0.0`；整年 `y = int(months // 12)`，余月 `rem = months - y * 12`：
     - `rem == 0` -> `float(y)`；`0 < rem < 6` -> `y + 0.5`；`rem >= 6` -> `y + 1.0`。
4. `estimate_compensation(req: CompensationRequest) -> CompensationResult`：
   - 优先级：`months = req.months_worked if req.months_worked is not None else parse_tenure_months(req.tenure_text)`；`salary = req.monthly_salary if req.monthly_salary is not None else parse_salary_yuan(req.salary_text)`。
   - 封顶规则：若 `req.local_avg_salary` 不为空且 `salary > 3 * req.local_avg_salary`，则 `capped = True`，`capped_salary = round(3 * req.local_avg_salary, 2)`，`capped_years = min(n_years, 12.0)`；否则 `capped = False`，`capped_salary = salary`，`capped_years = n_years`。
   - 判定 `multiplier` 与 `legal_basis`：
     - `termination_reason` 含 `("违法辞退", "违法解除", "开除", "无故辞退")`：`multiplier = 2.0`，`notice_pay = 0.0`（2N 与代通知金不叠加），`legal_basis = ["《劳动合同法》第87条", "《劳动合同法》第47条"]`；
     - 含 `("协商解除", "裁员", "经济性裁员", "被动离职", "被迫离职", "拖欠工资", "未缴社保", "客观情况")`：`multiplier = 1.0`，`notice_pay = round(capped_salary, 2) if req.without_notice else 0.0`，`legal_basis = ["《劳动合同法》第46条", "《劳动合同法》第47条"]`（`without_notice=True` 时追加 `"《劳动合同法》第40条"`）；
     - 含 `("未签劳动合同", "未签合同")`：`multiplier = 1.0`，`capped_years = min(max(months - 1.0, 0.0), 11.0)`（公式按月数算双倍工资差额），`notice_pay = 0.0`，`legal_basis = ["《劳动合同法》第82条"]`；
     - 其他/为空：`multiplier = 1.0`（按 `N` 预估）并写入 `notes` 提示“未识别具体解除类型，暂按 N 估算”。
   - `total_amount = round(multiplier * capped_years * capped_salary + notice_pay, 2)`。

### 2.3 挂载路由：`backend/src/api/cases.py`（当前 107 行，严禁改 `api/rag.py`！）
- 新增接口：`POST /api/v1/rag/compensation/estimate`
- 权限：`_auth: AuthContext = Depends(get_current_auth)`
- 请求体：`CompensationRequest`，响应体：`CompensationResult`
- 直接调用 `estimate_compensation(payload)` 返回，预计 `cases.py` 增至 ~116 行（远低于 200 行）。

### 2.4 前端接入（严格控制 `RagWorkspaceView.vue <= 200` 行）
- **新增 `frontend/src/api/compensationClient.ts`（`<= 40` 行）**：导出 `CompensationRequest`、`CompensationResult` 与 `estimateCompensation(token, body)`。
- **新增 `frontend/src/components/CompensationCard.vue`（`<= 150` 行）**：接收 `token: string` 与可选 `slots?: Record<string, string>`；支持自动回填 `slots.tenure` / `slots.salary` / `slots.termination_reason` 并允许手动微调，点击「试算赔偿金」调用接口展示 `total_amount`、`formula`、`legal_basis` 与 `notes`。
- **挂载位置（`ChatThreadPanel.vue` 当前 68 行，`RagWorkspaceView.vue` 当前 199 行）**：
  - 在 `ChatThreadPanel.vue` 增加可选 prop `token?: string` 与 `caseSlots?: Record<string, string>`，在组件底部挂一行 `<CompensationCard v-if="token && messages.length" :token="token" :slots="caseSlots" />`；
  - 在 `RagWorkspaceView.vue` 的 `<ChatThreadPanel ... />` 仅补充传递 `:token="token" :case-slots="lastCaseSlots"`（直接修改同一行不新增行数，确保 `RagWorkspaceView.vue <= 200` 行）。

## 3. 改动范围与红线（Scope & Non-Goals）
- **允许新增**：
  - `backend/src/schemas/compensation.py`
  - `backend/src/services/compensation_service.py`
  - `frontend/src/api/compensationClient.ts`
  - `frontend/src/components/CompensationCard.vue`
  - `backend/tests/test_010_compensation.py`
- **允许修改**：
  - `backend/src/api/cases.py`
  - `frontend/src/components/ChatThreadPanel.vue`
  - `frontend/src/views/RagWorkspaceView.vue`
  - `docs/API_SPEC.md`、`docs/PRD.md`、`docs/CODE_INDEX.md`
- **严禁触碰的红线**：
  - **严禁修改 `init_db.sql`**、`backend/src/api/rag.py`、`backend/src/services/rag_service.py`、`backend/src/services/rag_stream_service.py`；
  - **禁止在计算服务中调用任何 LLM / 数据库**；
  - 全仓所有源码文件严格 `<= 200` 行。

## 4. 不可篡改的考卷（Test Spec — 落入 `backend/tests/test_010_compensation.py`）
| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） |
| :--- | :--- | :--- | :--- |
| TC-01 | 工龄折算边界 | 分别输入 `"5个月"`、`"6个月"`、`"2年3个月"`、`"2年6个月"` | `n_years` 依次为 `0.5`、`1.0`、`2.5`、`3.0` |
| TC-02 | 月薪单位与 2N | 输入 `tenure_text="3年"`, `salary_text="1.2万"`, `termination_reason="违法辞退"` | `parsed_salary == 12000.0`，`multiplier == 2.0`，`total_amount == 72000.0`，`legal_basis` 含第87条 |
| TC-03 | N+1 与 3 倍社平封顶 | `months_worked=180`（15年），`salary_text="30k"`，`termination_reason="裁员"`，`without_notice=True`，`local_avg_salary=8000` | `capped is True`，`capped_salary == 24000.0`，`capped_years == 12.0`，`notice_pay == 24000.0`，`total_amount == 312000.0` |
| TC-04 | 未签劳动合同双倍差额 | `months_worked=6`，`monthly_salary=5000`，`termination_reason="未签劳动合同"` | `total_amount == 25000.0`（满1年最多11个月，6个月计5个月差额），`legal_basis` 含第82条 |
| TC-05 | HTTP 路由与鉴权 | 未带 Token 请求 `POST /api/v1/rag/compensation/estimate`；带有效 JWT 请求合法体 | 无 Token 返回 `401`；带 Token 返回 `200` 且字段与 `CompensationResult` 完整一致 |
| TC-06 | 构建与 200 行门禁 | 运行 `pnpm type-check && pnpm build` 与 `make test` | 前端 0 error，全仓前后端源码 `<= 200` 行，全量测试通过 |

## 5. ZCode / DeepSeek Flash 施工交付清单
- [ ] `make test` 真实终端输出（含 `TC-01 ~ TC-06` 与全部历史测试通过）
- [ ] `pnpm type-check && pnpm build` 0 error 输出
- [ ] `python scripts/gen_code_index.py` 已更新
- [ ] `python pack_review.py` 生成轻量审稿 `.zip` 完整路径与大小
- [ ] `git diff --stat`（确认未修改红线外文件）且未执行 `git push`
