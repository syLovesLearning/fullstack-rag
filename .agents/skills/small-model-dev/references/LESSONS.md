# Small-Model Dev Lessons（持续进化经验库）

> 每次低端模型（如 DeepSeek Flash）施工验收后，把暴露出的卡点追加到本文件，持续优化拆单粒度与提示词。

## 经验记录

### L-01（来源：010 赔偿试算器）
- **卡点现象**：核心入口文件（`api/rag.py` 198 行、`RagWorkspaceView.vue` 199 行）几乎满员，轻量模型往旧文件加代码极易踩爆 200 行测试红线，导致全仓 6 个行数门禁同时失败。
- **改进动作**：拆单前必查 `CODE_INDEX.md` 行数；新接口优先挂到余量充足的路由文件（如 `api/cases.py`）或新建文件，前端卡片优先挂入子组件（如 `ChatThreadPanel.vue`）。

### L-02（来源：006 / 009 Windows 环境）
- **卡点现象**：`Makefile` 写死 `.venv/bin/pytest` 且 PowerShell 拦截 `pnpm.ps1`，轻量模型在 Windows 下容易在测试命令上反复试错。
- **改进动作**：统一要求模型在收尾时只运行 `python scripts/verify.py`，不再让模型自己拼 `pytest` / `pnpm` 平台路径。

### L-03（来源：009 向后兼容 Fake Repo）
- **卡点现象**：给 `EvalRepo.create_case` 新增可选参数后，路由层无条件透传关键字参数导致旧测试里的 `_FakeEvalRepo` 报 `TypeError`。
- **改进动作**：拆单时如给已有 Repo 方法加可选参数，必须明确要求“仅当参数非空时透传，或先核对旧测试 Fake 类签名”。

### L-04（来源：008/fix 交互体验缺陷）
- **卡点现象**：将“后端耗时监控 + 前端排序反转 + 引用滚动跳转”混在一个大需求里，小模型容易漏掉 Vue 响应式代理、跨轮次来源切换或 DOM `scrollIntoView` 细节。
- **改进动作**：把前端交互与监控拆分为 `fix-001`（耗时/TTFT 时间线）、`fix-002`（对话排序与 `[n]` 跳转）、`fix-003`（法条精确匹配与宽表样式），每单仅改 2~4 个文件。
