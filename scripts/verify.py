"""跨平台统一门禁脚本（兼容 Windows / macOS / Linux），输出紧凑 ACI 诊断摘要。"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def _backend_python() -> str:
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        cand = BACKEND / rel
        if cand.is_file():
            return str(cand)
    return sys.executable


def _pnpm_cmd() -> str:
    return "pnpm.cmd" if os.name == "nt" else "pnpm"


def _tail(text: str, limit: int = 8) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return " | ".join(lines[-limit:]) if lines else "(无输出)"


def _print_aci_fail(gate: str, scope: str, reason: str, hint: str, rerun: str) -> int:
    print(
        f"\n[VERIFY FAILED] 共 1 项门禁未通过（其余已通过项无需改动）\n"
        f"- 失败标签：[{gate}]\n"
        f"- 关联路径：{scope}\n"
        f"- 错因摘要：{reason}\n"
        f"- 修复指引：{hint}\n"
        f"- 复检命令：{rerun}"
    )
    return 1


def _run_quiet(cmd: list[str], cwd: Path, gate: str, hint: str, rerun: str, env: dict[str, str] | None = None) -> int:
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode == 0:
        print(f"[PASS] {gate}")
        return 0
    reason = _tail((proc.stderr or "") + "\n" + (proc.stdout or ""))
    return _print_aci_fail(gate, str(cwd), reason, hint, rerun)


def _check_line_limits() -> int:
    offenders: list[str] = []
    near_limit: list[str] = []
    for base, globs in ((BACKEND / "src", ("*.py",)), (FRONTEND / "src", ("*.vue", "*.ts"))):
        for g in globs:
            for p in sorted(base.rglob(g)):
                n = len(p.read_text(encoding="utf-8").splitlines())
                rel = p.relative_to(ROOT).as_posix()
                limit = 185 if rel == "backend/src/services/rag_service.py" else 200
                if n > limit:
                    offenders.append(f"{p}={n}/{limit}")
                elif n >= limit - 15:
                    near_limit.append(f"{rel}={n}/{limit}")
    if offenders:
        return _print_aci_fail(
            "LINE_LIMIT", offenders[0].split("=")[0], f"超出源码行数红线: {', '.join(offenders)}",
            "拆分子模块/子组件或合并样式，严禁修改历史测试或删除已有注释绕过", "python scripts/verify.py --fast",
        )
    warn = f"（预警: {', '.join(near_limit)}）" if near_limit else ""
    print(f"[PASS] LINE_LIMIT{warn}")
    return 0


def _check_api_spec_drift() -> int:
    sys.path.insert(0, str(ROOT / "scripts"))
    from gen_code_index import scan_python_file  # noqa: PLC0415

    spec_text = (ROOT / "docs" / "API_SPEC.md").read_text(encoding="utf-8")
    missing: list[str] = []
    for py_file in sorted((BACKEND / "src").rglob("*.py")):
        if py_file.name == "__init__.py":
            continue
        _, _, _, routes = scan_python_file(py_file)
        for method, path, _ in routes:
            if path not in spec_text:
                missing.append(f"{method} {path} ({py_file})")
    if missing:
        return _print_aci_fail(
            "API_SPEC_DRIFT", str(ROOT / "docs" / "API_SPEC.md"), f"未登记路由: {', '.join(missing)}",
            "先在 docs/API_SPEC.md 补充路由契约，严禁修改或跳过门禁脚本", "python scripts/verify.py --fast",
        )
    print("[PASS] API_SPEC_DRIFT")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Fullstack RAG 跨平台统一门禁脚本")
    parser.add_argument("--fast", action="store_true", help="跳过前端 build，仅跑 pytest + type-check + 行数门禁")
    args = parser.parse_args()

    py = _backend_python()
    pnpm = _pnpm_cmd()
    env = {**os.environ, "PYTHONPATH": "."}

    if _run_quiet([py, "-m", "pytest", "-q"], BACKEND, "PYTEST", "定位失败用例并修复业务/测试实现，严禁删改或放宽历史测试绕过", f'"{py}" -m pytest -q', env=env) != 0:
        return 1
    if _run_quiet([pnpm, "type-check"], FRONTEND, "TYPE_CHECK", "修复 TypeScript 类型报错，严禁使用 any 敷衍或修改历史测试绕过", f"{pnpm} type-check") != 0:
        return 1
    if not args.fast and _run_quiet([pnpm, "build"], FRONTEND, "FRONTEND_BUILD", "检查 Vite 打包与组件引用错误，严禁修改历史测试绕过", f"{pnpm} build") != 0:
        return 1
    if _check_line_limits() != 0:
        return 1
    if _check_api_spec_drift() != 0:
        return 1
    if _run_quiet([py, "scripts/gen_code_index.py"], ROOT, "CODE_INDEX", "检查 Python/Vue 语法是否可被 AST 正常解析", f'"{py}" scripts/gen_code_index.py') != 0:
        return 1

    print("[ALL PASSED] 全部门禁通过，可进入 pack_review.py 打包或提交。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
