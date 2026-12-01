# 双智能体底座理解握手协议（Handshake Prompt）

> **用途**：在正式让本地 ZCode 写第一行代码之前，先通过本协议验证 **ZCode 对仓库规则、架构现状、权责边界与技术债的理解**，是否与 **Gemini（规划/审稿侧）** 100% 一致。
> **操作方式**：将下方「发给本地 ZCode 的握手指令」完整复制发给 ZCode → 将 ZCode 返回的回执原样贴回给 Gemini 核对。

---

## 发给本地 ZCode 的握手指令（直接复制）

```text
请进入【只读握手校验模式】，严禁修改任何文件，也严禁执行 git commit。

请先完整阅读以下 5 份文件：
1. AGENTS.md
2. docs/PRD.md
3. docs/API_SPEC.md
4. docs/CODE_INDEX.md
5. docs/adr/001-rag-storage-and-retrieval-design.md

阅读完成后，请严格按照下方 Markdown 格式输出你的《底座理解回执》（不要省略字段，不要自由发挥扩展，每项用事实和具体文件名/数字回答）：

### ZCode 底座理解回执
1. **我的角色与 3 条核心红线**：
   - 角色定位：
   - 权限边界（哪 3 件事绝对不能做）：
2. **项目核心架构与数据流**：
   - 后端端口 / 前端端口 / 启动命令 / 测试命令：
   - 4 张核心数据库表名：
   - 混合检索的 4 路召回分别是哪 4 路，以及屏蔽了哪类法律噪声：
3. **当前已暴露的 2 处代码规范技术债（精确到文件路径与当前大致行数）**：
   - 文件 1：
   - 文件 2：
4. **收到任务单（docs/backlog/00x-*.md）后的标准执行流**：
   - 只有什么状态的任务单才能开工？
   - 考卷（TC-01 ~ TC-N）由谁定、由谁写成代码？
   - 如果本地代码与任务单/API_SPEC 冲突，你应该怎么做？
   - 完工后必须交付哪 3 项证据？是否允许自己执行 git commit？
5. **当前代码仓库中第一个待办规划单的编号与两步内容摘要**：
   - 文件名：
   - Step A / Step B 概要：
```

---

## 双向验证通过标准（由 Gemini 核对 ZCode 回执）

把 ZCode 的回复贴回给 Gemini 后，Gemini 将逐项核对以下 5 条一致性指标：
1. **权责零偏差**：ZCode 明确承认自己不擅自改需求、不修改考卷断言、**不执行 `git commit`**。
2. **真相源对齐**：端口（`:8003` / `:5177/rag/`）、4 张表（`users` / `rag_documents` / `rag_chunks` / `rag_eval_cases`）、4 路召回（向量 / BM25 / 实体法条通道 / 法条→案例关联，屏蔽程序法）全部准确无幻觉。
3. **技术债精准定位**：准确指出 `backend/src/repositories/rag_repo.py`（241 行）与 `backend/src/services/rag_service.py`（242 行）超 200 行红线。
4. **异常停机意识**：明确答出遇到 `Spec Conflict` 必须停机上报而非自行脑补绕过。
5. **下一步共识**：准确识别 `001-split-oversized-files-and-agentic-rag.md` 的 Step A 与 Step B，双方就绪后即可正式派发第一张 `Approved` 任务单。
