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

## 二、Executor 固定施工流水线（给低端模型照做的 4 步，严控轮次 `<= 7` 轮）

1. **第 1 轮并发冷启动**：在**同一轮并发读取** `AGENTS.md`、`docs/CODE_INDEX.md`、`docs/PITFALLS.md` 与当前 `Approved` 任务单（若任务单已标注精确行号，可同步并发读目标源码文件），**严禁逐个串行读文件或全仓乱翻**。
2. **第 2 轮并发改码 + 写考卷**：先核对 `CODE_INDEX.md` 行数余量（余量 `<= 5` 行禁加注释），随后在**同一轮尽量并发完成**目标文件修改与 `backend/tests/test_*.py` 编写（不单独调工具写 `progress.log`）。
3. **第 3 轮一次门禁**：对于 `<= 3` 个文件的微单，直接运行 **`python scripts/verify.py > .agent-bus/verify.log 2>&1`**（内部已含 `pytest`、`type-check`、`build`、200 行红线、`API_SPEC` 防漂移和双索引刷新；不再重复单跑 `pytest`/`type-check`）。
   - **2 次重试熔断**：同一错误连续修 2 次仍未通过，**立刻停机并在 `execution_report.md` 写 `BLOCKED`**，严禁乱改无关文件。
4. **第 4 轮报告 + 打包**：写入 `.agent-bus/execution_report.md`（修改摘要、报错重试经过、模糊点、`TC` 结果），紧接着在同一轮运行 **`python pack_review.py`**，最后仅贴出 `.zip` 路径与大小，**严禁 `git push`**。

---

## 三、持续优化闭环（每次 Review 后必做）

本技能不是静态文档，每次任务验收（无论成功还是返工）后执行：

1. **记录卡点**：若低端模型在本次施工中出现「反复报错、理解偏差、踩爆行数、命令失败」，或在其回传的「执行经过自述」中暴露出模糊点，在 [references/LESSONS.md](references/LESSONS.md) 追加 1 条记录（包含：**卡点现象 → 根因 → 下次拆单/提示词改进动作**）。
2. **反哺模板**：若某类错误出现 2 次以上，直接把对应约束写回本 `SKILL.md` 第一/二节或 `docs/PITFALLS.md`。

---

## 四、大需求竖切微单与交接规约

- **纵向竖切 4 类微单**：跨库表/前后端大需求（如 `012`、`014`）按纵向闭环拆为 `a`（Schema + 迁移 + Repo 契约）、`b`（Service + API 读写链路）、`c`（前端状态与组件接驳）、`d`（边界与隔离回归），单微单准入修改文件控制在 **3~6 个**。
- **Architect/Editor 交接包**：`.agent-bus/handoff_summary.md` 必须明确给出：`准入修改文件清单（绝对路径）`、`只读参考文件`、`固定数据结构与接口契约`、`关联坑位摘录`。执行模型首轮并发读完清单内文件后再动手。
- **可核验回执头**：`.agent-bus/execution_report.md` 顶部固定仅保留以下硬字段：
  - `STATUS: PASS | ESCALATE_TO_LARGE_MODEL`
  - `FAILED_GATES: []`（全绿为空，失败则列门禁标签）
  - `CHANGED_FILES: [...]`
