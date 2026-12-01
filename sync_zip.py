"""Windows / macOS 跨平台安全同步脚本：将下载目录的最新 zip 增量同步到当前工程。

特性：
  1. 自动扫描下载目录中最新的 fullstack-rag-*.zip（也可通过 --zip 指定）。
  2. 同步前自动备份当前 backend/src 与 frontend/src 到系统临时目录，防止误覆盖本地修改。
  3. 严格排除 .venv、node_modules、.env、__pycache__、.git、uploads、logs、yarn.lock。
  4. 遇到 Windows 文件锁时友好提示先停止 run.py，绝不半截强冲或覆盖本地环境配置。
"""

import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent
EXCLUDE_DIRS = {".venv", "node_modules", "__pycache__", ".git", "uploads", "logs", ".pytest_cache", "dist", "release"}
EXCLUDE_FILES = {".env", ".env.product", "yarn.lock", ".DS_Store"}


def _find_latest_zip() -> Path:
    downloads = Path.home() / "Downloads"
    candidates = sorted(downloads.glob("fullstack-rag-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        raise FileNotFoundError(f"未在 {downloads} 中找到 fullstack-rag-*.zip，请先下载压缩包或使用 --zip 指定路径")
    return candidates[0]


def _backup_sources() -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_dir = Path(tempfile.gettempdir()) / f"rag_sync_backup_{ts}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for rel in ("backend/src", "frontend/src"):
        src = ROOT / rel
        if src.exists():
            shutil.copytree(src, backup_dir / rel.replace("/", "_"), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return backup_dir


def _should_skip(rel_parts: tuple[str, ...]) -> bool:
    if any(part in EXCLUDE_DIRS for part in rel_parts):
        return True
    name = rel_parts[-1]
    return name in EXCLUDE_FILES or name.endswith(".pyc")


def sync_from_zip(zip_path: Path, dry_run: bool = False) -> None:
    if not zip_path.exists():
        raise FileNotFoundError(f"压缩包不存在: {zip_path}")

    print(f"[sync] 源文件: {zip_path}")
    print(f"[sync] 目标目录: {ROOT}")

    backup_dir = None if dry_run else _backup_sources()
    if backup_dir:
        print(f"[backup] 已备份本地源码到: {backup_dir}")

    copied = 0
    locked: list[str] = []

    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            parts = Path(info.filename).parts
            # 去掉顶层 fullstack-rag/ 目录前缀
            rel_parts = parts[1:] if parts and parts[0] == "fullstack-rag" else parts
            if not rel_parts or _should_skip(rel_parts):
                continue

            dst = ROOT.joinpath(*rel_parts)
            if dry_run:
                print(f"  [dry-run] {Path(*rel_parts)}")
                copied += 1
                continue

            dst.parent.mkdir(parents=True, exist_ok=True)
            data = zf.read(info.filename)
            if dst.exists() and dst.read_bytes() == data:
                continue
            try:
                dst.write_bytes(data)
                copied += 1
            except PermissionError:
                locked.append(str(Path(*rel_parts)))

    if locked:
        print("\n[error] 以下文件正在被占用（Windows 文件锁），请先在运行 run.py 的终端按 Ctrl+C 停止服务后重试：")
        for f in locked[:10]:
            print(f"  - {f}")
        sys.exit(1)

    print(f"[done] 同步完成，共更新 {copied} 个文件（本地 .env / .venv / node_modules / uploads 已完整保留）。")


def main() -> None:
    ap = argparse.ArgumentParser(description="安全增量同步 fullstack-rag 压缩包")
    ap.add_argument("--zip", type=Path, default=None, help="指定 zip 路径（默认自动选 Downloads 最新包）")
    ap.add_argument("--dry-run", action="store_true", help="仅预览将要同步的文件，不实际写入")
    args = ap.parse_args()

    zip_path = args.zip.expanduser().resolve() if args.zip else _find_latest_zip()
    sync_from_zip(zip_path, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
