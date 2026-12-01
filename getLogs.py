"""本地一键拉取服务器 fullstack-rag 与 Nginx 错误日志。"""

import argparse
from datetime import datetime
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent


def main() -> None:
    ap = argparse.ArgumentParser(description="拉取服务器 fullstack-rag 与 Nginx 日志")
    ap.add_argument("--host", default="aliyun3d")
    ap.add_argument("--lines", type=int, default=150)
    args = ap.parse_args()

    remote_cmd = (
        f"echo '=== [1] Python 后端日志 (fullstack-rag) ===' && "
        f"sudo journalctl -u fullstack-rag -n {args.lines} --no-pager && "
        f"echo '\n=== [2] Nginx 错误日志 (/var/log/nginx/error.log) ===' && "
        f"sudo tail -n {args.lines} /var/log/nginx/error.log"
    )
    res = subprocess.run(["ssh", args.host, remote_cmd], capture_output=True, text=True)
    output = (res.stdout or "") + ("\n[STDERR]\n" + res.stderr if res.stderr else "")

    logs_dir = ROOT / "logs"
    logs_dir.mkdir(exist_ok=True)
    out_file = logs_dir / f"server_rag_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    out_file.write_text(output, encoding="utf-8")
    print(f"[logs] 已保存完整日志到: {out_file}")


if __name__ == "__main__":
    main()
