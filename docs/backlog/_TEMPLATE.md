# [编号] 任务名称（如：002-low-score-refusal）

- **状态**：Draft（待确认） / Approved（允许 ZCode 施工） / In-Review（待 Gemini 审稿） / Done（已合入）
- **提出日期**：YYYY-MM-DD
- **责任分工**：规约 / 考卷 / Code Review / 合入 = Gemini ｜ 编码 / 单测 / 跑测 / `pack_review.py` 交付 = ZCode

## 1. 目标与背景（Why）
> 一到两句话说明本次解决什么具体问题或 Bad Case。

## 2. 契约与数据结构（Contract — ZCode 必须逐字对齐）
- 接口变更（同步记录到 `docs/API_SPEC.md`）：
- 字段名 / 类型 / 默认值 / 错误码：

## 3. 改动范围与红线（Scope & Non-Goals）
- **允许修改的文件**：
  - `path/to/file1.py`
  - `path/to/file2.py`
- **严禁触碰的红线**：
  - 禁止修改 `init_db.sql` / 无关路由 / 已有测试断言（除非本单明确允许）

## 4. 不可篡改的考卷（Test Spec — ZCode 必须逐条翻译为 pytest）
| 用例 ID | 场景类型 | 输入条件 | 预期结果（硬断言） |
| :--- | :--- | :--- | :--- |
| TC-01 | 正常路径 | | |
| TC-02 | 边界/异常 | | |
| TC-03 | 权限/安全 | | |
| TC-04 | 回归底线 | 运行 `make test` | 原有全部测试保持全绿，0 回归 |

## 5. ZCode 施工交付清单（链路结尾必须全部完成并贴出）
- [ ] `make test` 真实终端输出（显示 TC-01 ~ TC-N 全部通过）
- [ ] 已执行 `python scripts/gen_code_index.py`（如涉及文件/符号变更）
- [ ] **已执行 `python pack_review.py` 生成轻量审稿 `.zip` 包，并贴出完整路径与大小**
- [ ] `git diff --stat`（确认无越界文件）
- [ ] **确认未执行 `git push` 或合并主分支**

## 6. Gemini Code Review 与提交记录（由 Gemini 填写）
- **Review 结论**：Pending / Approved / Changes Requested
- **核查项**：考卷覆盖 / 越界检查 / 200 行红线 / 安全边界 / 文档同步
- **标准 Commit Message**：`feat(scope): ...`
