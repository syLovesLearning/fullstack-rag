---
name: small-model-dev
description: >-
  Workflow, task-splitting rules, and continuous-improvement playbook for
  enabling lightweight/low-end models (e.g., DeepSeek Flash) to build code
  reliably in this repository. Activate when splitting tasks for small models,
  executing a small-model ticket, or recording post-task lessons.
---

# Small-Model Dev Skill（低端模型高效编码与持续进化指南）

本技能用于解决“轻量/低端模型在复杂仓库中容易超上下文、改超 200 行红线、漏掉边界或把环境命令跑错”的问题，并内置**持续进化闭环**。

---

## 一、Planner 拆单铁律（写给规划者的 5 条硬标准）

给低端模型派发任务前，必须先按下面 5 条检查任务单（`docs/backlog/0xx-*.md` 或 `fix-0xx-*.md`）：

1. **单单微目标（<= 3~4 个源码文件）**：不要把“后端新逻辑 + 数据库迁移 + 前端大改”塞进同一张单。能拆成 `fix-001`（监控）、`fix-002`（交互）就坚决拆开。
2. **先查余量再指定文件**：查 [docs/CODE_INDEX.md](../../../docs/CODE_INDEX.md) 中的 `Lines` 列。若目标文件剩余行数 `< 20` 行（如 `185/200` 以上），**禁止让低端模型直接往里加功能**，必须在单子里明确写出“新建独立文件 X”或“先拆出子组件”。
3. **契约写死到函数签名**：不要写“完善某逻辑”，要写死：
   - 精确文件路径；
   - 精确函数名、入参类型、返回值字段；
   - 精确的边界数值与正则/CSS 类名。
4. **给出最小测试闭环**：考卷 `TC-01 ~ TC-N` 尽量用轻量 Mock / 纯函数断言，让模型改完 1 个文件就能在 2 秒内跑通 `pytest tests/test_xxx.py -q`。
5. **显式写明“禁止触碰的文件”**：把无关高危文件列入 `严禁触碰的红线`，防止模型顺手重构。

---

## 二、Executor 固定施工流水线（给低端模型照做的 5 步）

1. **冷启动只读 4 个入口**：按顺序只读 `AGENTS.md` → `docs/CODE_INDEX.md` → `docs/PITFALLS.md` → 当前 `Approved` 任务单，**严禁全仓乱翻**。
2. **动手前先看行数余量**：打开要改的文件前先核对 `CODE_INDEX.md` 里的行数，确保改完后仍 `<= 200` 行（`rag_service.py <= 185`）。
3. **小步快跑 + 进度心跳（改一块测一块）**：
   - 每完成一步（`READ_OK` / `BACKEND_OK` / `TEST_OK` / `FRONTEND_OK` / `VERIFY_OK` / `PACK_OK`），向 `.agent-bus/progress.log` 追加一行：`[HH:MM] <ticket> <STAGE> - <简述>`（该目录已 `.gitignore`，不污染 Git）；
   - 先改后端/纯函数并写好对应 `TC` 测试 → 立刻跑 `backend/.venv/Scripts/python.exe -m pytest tests/test_xxx.py -v`（Unix 用 `.venv/bin/pytest`）；
   - 再改前端文件 → 跑 `pnpm.cmd type-check`（Unix 用 `pnpm type-check`）。
   - **2 次重试熔断**：同一错误或同一文件连续修 2 次仍未通过，**立刻停机并在 `progress.log` 写 `BLOCKED`**，严禁盲目乱改无关文件。
4. **最终统一门禁**：全部改完后运行 **`python scripts/verify.py`** 并把完整输出保存至 `.agent-bus/verify.log`（自动覆盖全量 `pytest`、`type-check`、`build`、200 行红线、`API_SPEC` 防漂移和双索引刷新）。
5. **打包与经过回传**：将本单修改摘要、报错重试经过及模糊点写入 `.agent-bus/execution_report.md`，再运行 **`python pack_review.py`**（自动将 `.agent-bus/*` 打入审稿包 `_review_meta/agent_bus/`），最后仅需贴出审稿 `.zip` 路径与大小，**严禁 `git push`**。

---

## 三、持续优化闭环（每次 Review 后必做）

本技能不是静态文档，每次任务验收（无论成功还是返工）后执行：

1. **记录卡点**：若低端模型在本次施工中出现「反复报错、理解偏差、踩爆行数、命令失败」，或在其回传的「执行经过自述」中暴露出模糊点，在 [references/LESSONS.md](references/LESSONS.md) 追加 1 条记录（包含：**卡点现象 → 根因 → 下次拆单/提示词改进动作**）。
2. **反哺模板**：若某类错误出现 2 次以上，直接把对应约束写回本 `SKILL.md` 第一/二节或 `docs/PITFALLS.md`。
