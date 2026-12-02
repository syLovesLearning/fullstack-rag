"""跨平台统一门禁脚本（兼容 Windows / macOS / Linux），供所有 Agent 一键自检。"""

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


def _run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> int:
    print(f"\n>>> [{' '.join(cmd)}] (cwd={cwd.relative_to(ROOT) if cwd != ROOT else '.'})")
    proc = subprocess.run(cmd, cwd=cwd, env=env)
    return proc.returncode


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
                    offenders.append(f"{rel}={n}/{limit}")
                elif n >= limit - 15:
                    near_limit.append(f"{rel}={n}/{limit}")
    if near_limit:
        print(f"[警告] 接近行数上限（余量 <= 15 行，后续建议先拆分）: {', '.join(near_limit)}")
    if offenders:
        print(f"[失败] 超出源码行数红线: {', '.join(offenders)}")
        return 1
    print("[通过] 全仓前后端源码均符合行数红线")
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
                missing.append(f"{method} {path} ({py_file.name})")
    if missing:
        print(f"[失败] 发现未登记到 docs/API_SPEC.md 的路由（文档漂移）: {', '.join(missing)}")
        return 1
    print("[通过] 全部后端 HTTP 路由均已在 docs/API_SPEC.md 登记")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Fullstack RAG 跨平台统一门禁脚本")
    parser.add_argument("--fast", action="store_true", help="跳过前端 build，仅跑 pytest + type-check + 行数门禁")
    args = parser.parse_args()

    py = _backend_python()
    pnpm = _pnpm_cmd()
    env = {**os.environ, "PYTHONPATH": "."}

    if _run([py, "-m", "pytest", "-q"], BACKEND, env=env) != 0:
        return 1
    if _run([pnpm, "type-check"], FRONTEND) != 0:
        return 1
    if not args.fast and _run([pnpm, "build"], FRONTEND) != 0:
        return 1
    if _check_line_limits() != 0:
        return 1
    if _check_api_spec_drift() != 0:
        return 1
    if _run([py, "scripts/gen_code_index.py"], ROOT) != 0:
        return 1

    print("\n[ALL PASSED] 全部门禁通过，可进入 pack_review.py 打包或提交。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
