"""跨平台一键本地开发启动器：自动准备环境、同步表结构并并发拉起后端 (8003) 与前端 (5177)。

用法：
  python3 run.py                      默认 dev 模式启动前后端（含自动迁移）
  python3 run.py --prod               以 ENV=prod 启动后端（启用 PasscodeGate 口令门）
  python3 run.py --skip-migrate       跳过 PostgreSQL 建表迁移直接启动
  python3 run.py --backend-only       仅启动后端 FastAPI
  python3 run.py --frontend-only      仅启动前端 Vite
  python3 run.py --port 8003 --fe-port 5177
"""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FRONTEND = ROOT / "frontend"
BACKEND = ROOT / "backend"
IS_WIN = sys.platform == "win32"


def _find_pnpm() -> str:
    cmd = shutil.which("pnpm") or (shutil.which("pnpm.cmd") if IS_WIN else None)
    if not cmd:
        raise RuntimeError("未检测到 pnpm，请先安装 Node.js 与 pnpm")
    return cmd


def _ensure_backend_env() -> Path:
    env_file = BACKEND / ".env"
    example = BACKEND / ".env.example"
    if not env_file.exists() and example.exists():
        shutil.copyfile(example, env_file)
        print(f"[setup] 已生成 {env_file}，请确认 PG_DSN 与 LLM_API_KEY 配置")

    vpy = BACKEND / ".venv" / ("Scripts/python.exe" if IS_WIN else "bin/python")
    if not vpy.exists():
        print("[setup] 正在创建后端虚拟环境 backend/.venv 并安装依赖 ...")
        subprocess.run([sys.executable, "-m", "venv", str(BACKEND / ".venv")], check=True)
        subprocess.run([str(vpy), "-m", "pip", "install", "-e", ".[dev]"], cwd=BACKEND, check=True)
    return vpy


def _ensure_frontend_deps(pnpm: str) -> None:
    if not (FRONTEND / "node_modules").exists():
        print("[setup] 正在安装前端依赖 frontend/node_modules ...")
        res = subprocess.run([pnpm, "install"], cwd=FRONTEND)
        if res.returncode != 0:
            raise SystemExit(
                f"[error] 前端依赖安装失败 (exit {res.returncode})，请向上查看 pnpm 报错信息，"
                "或手动执行: cd frontend && pnpm install"
            )


def _run_migrate(vpy: Path) -> None:
    print("[migrate] 正在同步 PostgreSQL 数据库与 pgvector 表结构 ...")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND)
    subprocess.run([str(vpy), str(BACKEND / "src" / "infra" / "migrate.py")], cwd=BACKEND, env=env, check=True)


def _spawn(cmd: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen:
    kwargs: dict = {"cwd": str(cwd), "env": env}
    if IS_WIN:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(cmd, **kwargs)


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    try:
        if IS_WIN:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except ProcessLookupError:
        pass


def main() -> None:
    ap = argparse.ArgumentParser(description="一键启动 fullstack-rag 前后端本地服务")
    ap.add_argument("--host", default="127.0.0.1", help="后端监听地址，默认 127.0.0.1")
    ap.add_argument("--port", type=int, default=8003, help="后端监听端口，默认 8003")
    ap.add_argument("--fe-port", type=int, default=5177, help="前端开发端口，默认 5177")
    ap.add_argument("--prod", action="store_true", help="以 ENV=prod 启动后端（关闭热重载并启用口令门）")
    ap.add_argument("--skip-migrate", action="store_true", help="跳过数据库建表迁移")
    ap.add_argument("--backend-only", action="store_true", help="仅启动后端")
    ap.add_argument("--frontend-only", action="store_true", help="仅启动前端")
    args = ap.parse_args()

    if args.backend_only and args.frontend_only:
        raise SystemExit("--backend-only 与 --frontend-only 不能同时指定")

    vpy: Path | None = None
    pnpm: str | None = None
    if not args.frontend_only:
        vpy = _ensure_backend_env()
        if not args.skip_migrate:
            _run_migrate(vpy)
    if not args.backend_only:
        pnpm = _find_pnpm()
        _ensure_frontend_deps(pnpm)

    procs: list[tuple[str, subprocess.Popen]] = []

    def _cleanup(*_args: object) -> None:
        if not procs:
            return
        print("\n[run] 正在停止全部子进程 ...")
        for _, p in procs:
            _kill_tree(p)
        procs.clear()

    signal.signal(signal.SIGINT, lambda *a: (_cleanup(), sys.exit(0)))
    if not IS_WIN:
        signal.signal(signal.SIGTERM, lambda *a: (_cleanup(), sys.exit(0)))

    try:
        if not args.frontend_only and vpy is not None:
            be_env = os.environ.copy()
            be_env["PYTHONPATH"] = str(BACKEND)
            be_env["ENV"] = "prod" if args.prod else "dev"
            be_cmd = [str(vpy), "-m", "uvicorn", "src.main:app", "--host", args.host, "--port", str(args.port)]
            if not args.prod:
                be_cmd.append("--reload")
            print(f"[backend] 启动中 ({be_env['ENV']}) -> http://{args.host}:{args.port}")
            procs.append(("backend", _spawn(be_cmd, BACKEND, be_env)))

        if not args.backend_only and pnpm is not None:
            fe_env = os.environ.copy()
            fe_cmd = [pnpm, "dev", "--port", str(args.fe_port)]
            print(f"[frontend] 启动中 -> http://localhost:{args.fe_port}/rag/")
            procs.append(("frontend", _spawn(fe_cmd, FRONTEND, fe_env)))

        while True:
            for name, p in procs:
                rc = p.poll()
                if rc is not None:
                    print(f"[run] {name} 进程已退出 (code={rc})，正在回收其余服务 ...")
                    _cleanup()
                    sys.exit(rc)
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        _cleanup()


if __name__ == "__main__":
    main()
