"""通过本地 ZCode CLI 无头调用执行 Approved 微单，并汇总 execution_report.md 状态。"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ZCODE_CJS = Path(r"D:\Program Files\ZCode\resources\glm\zcode.cjs")


def _find_ticket(ticket: str) -> Path:
    backlog = ROOT / "docs" / "backlog"
    matches = sorted(backlog.glob(f"{ticket}*.md"))
    if not matches:
        raise FileNotFoundError(f"未找到任务单: docs/backlog/{ticket}*.md")
    return matches[0]


def _build_prompt(ticket: str, ticket_path: Path) -> str:
    rel = ticket_path.relative_to(ROOT).as_posix()
    branch = f"fix/{ticket}" if ticket.startswith("fix-") else f"feat/{ticket}"
    return (
        f"请严格按 AGENTS.md 与 .agents/skills/small-model-dev/SKILL.md 的「4 步低轮次流水线」执行 {ticket}：\n"
        f"1. 【第 1 轮并发读取】同一轮并发读取 AGENTS.md、.agents/skills/small-model-dev/SKILL.md、"
        f"docs/CODE_INDEX.md、docs/PITFALLS.md、{rel} 及 .agent-bus/handoff_summary.md（如适用）中的准入文件与只读参考文件。\n"
        f"2. 【切分支 + 并发施工】从 master 切出 {branch}，严格按 {rel} 第 2~3 节契约与红线修改/新增文件并编写考卷测试。"
        f"严禁修改红线外文件与历史测试，严禁启动本地服务。\n"
        f"3. 【一次门禁 + 2 轮熔断】运行 python scripts/verify.py > .agent-bus/verify.log 2>&1。"
        f"同一报错最多连续自修 2 轮；第 2 轮仍失败立即停机按 ESCALATE_TO_LARGE_MODEL 写报告。\n"
        f"4. 【报告 + 打包】在 .agent-bus/execution_report.md 顶部写入硬字段 STATUS / FAILED_GATES / CHANGED_FILES 及执行摘要，"
        f"紧接着运行 python pack_review.py（严禁 git push 或合并 master）。"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="调用本地 ZCode CLI 执行指定 Approved 微单")
    parser.add_argument("--ticket", required=True, help="任务单前缀，如 012c、014a、fix-003")
    parser.add_argument("--timeout", type=int, default=600, help="超时时间（秒），默认 600")
    args = parser.parse_args()

    zcode_cjs = Path(os.getenv("ZCODE_CJS", str(DEFAULT_ZCODE_CJS)))
    if not zcode_cjs.is_file():
        print(f"[ERROR] 未找到 ZCode CLI: {zcode_cjs}", file=sys.stderr, flush=True)
        return 2

    ticket_path = _find_ticket(args.ticket)
    prompt = _build_prompt(args.ticket, ticket_path)
    bus_dir = ROOT / ".agent-bus"
    bus_dir.mkdir(parents=True, exist_ok=True)
    run_log = bus_dir / "zcode_run.log"

    print(f"[run_zcode] 启动 ZCode CLI 执行 {ticket_path.name} (timeout={args.timeout}s)...", flush=True)
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    env.setdefault("ZCODE_BUILTIN_PROVIDER_CONFIG_FILE", r"D:\Program Files\ZCode\resources\config\provider\zcode-builtin.json")
    env.setdefault("ZCODE_PERSONAL_PROVIDER_CONFIG_FILE", str(Path.home() / ".zcode" / "v2" / "provider_config.json"))

    cmd = ["node", str(zcode_cjs), "-p", prompt, "--cwd", str(ROOT), "--mode", "yolo", "--no-color"]
    proc = subprocess.Popen(
        cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
    )

    def _pump(log_fp) -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="", flush=True)
            log_fp.write(line)
            log_fp.flush()

    rc = 1
    with run_log.open("w", encoding="utf-8", errors="replace") as log_fp:
        reader = threading.Thread(target=_pump, args=(log_fp,), daemon=True)
        reader.start()
        try:
            rc = proc.wait(timeout=args.timeout)
        except subprocess.TimeoutExpired:
            print(f"\n[run_zcode] 超时 ({args.timeout}s)，正在终止进程树 PID={proc.pid}...", flush=True)
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)
            else:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            rc = 124
        finally:
            reader.join(timeout=5)

    print(f"[run_zcode] ZCode exit_code={rc} | 日志={run_log}", flush=True)
    if rc == 124 and run_log.is_file():
        tail = "\n".join(run_log.read_text(encoding="utf-8", errors="replace").splitlines()[-30:])
        print(f"\n=== zcode_run.log (last 30 lines) ===\n{tail}", flush=True)

    report = bus_dir / "execution_report.md"
    if report.is_file():
        head = "\n".join(report.read_text(encoding="utf-8", errors="replace").splitlines()[:15])
        print(f"\n=== execution_report.md (top 15 lines) ===\n{head}", flush=True)
    else:
        print("[WARN] 未生成 .agent-bus/execution_report.md", flush=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
