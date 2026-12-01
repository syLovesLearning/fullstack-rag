# [编号] 任务名称（如：002-query-rewrite）

- **状态**：Draft（待确认） / Approved（已确认执行） / Done（已验收）
- **提出日期**：YYYY-MM-DD

## 1. 目的与背景
> 为什么要做这件事？解决什么具体问题或 Bad Case？

## 2. 本次会做什么（Scope）
- [ ] 改动点 1（预计修改文件：`path/to/file.py`）
- [ ] 改动点 2（预计修改文件：`path/to/file.vue`）

## 3. 明确不做什么（Non-Goals / 红线）
- 不修改：
- 不引入：

## 4. 输出验证标准（DoD）
- [ ] 自动化测试：`make test` 全绿，新增/更新对应单测
- [ ] 改动范围：`git diff --stat` 仅包含上述约定文件
- [ ] 业务验收：（例如：某 3 条 Bad Case 进入 Top-3 / Hit Rate 不低于 X%）
- [ ] 文档同步：更新 `docs/PRD.md` 并运行 `python3 scripts/gen_code_index.py`

## 5. 待用户确认点
- 确认项 1：
