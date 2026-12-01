"""轻量审稿打包脚本（专供 Gemini Code Review）：仅打包 Git 变更/新增文件 + diff 补丁 + 关键索引，带 MMDD-HHMM 时间戳防重名。"""

from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import subprocess
import zipfile

EXCLUDE_DIRS = {
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    "release",
    "uploads",
    "logs",
    "data",
}
EXCLUDE_FILES = {".env", ".env.local", ".env.product", ".DS_Store", "Thumbs.db", "migrate_from_mac.py"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".pyd", ".log", ".zip"}


def _is_excluded(rel: Path) -> bool:
    if any(part in EXCLUDE_DIRS for part in rel.parts):
        return True
    if rel.name in EXCLUDE_FILES or rel.suffix.lower() in EXCLUDE_SUFFIXES:
        return True
    return False


def _git_output(root: Path, args: list[str]) -> str:
    res = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return res.stdout if res.returncode == 0 else ""


def _collect_changed_files(root: Path) -> list[Path]:
    status_out = _git_output(root, ["status", "--porcelain", "-uall"])
    files: list[Path] = []
    seen: set[Path] = set()
    for line in status_out.splitlines():
        if len(line) < 4:
            continue
        code = line[:2]
        if "D" in code:
            continue
        raw_path = line[3:].strip()
        if " -> " in raw_path:
            raw_path = raw_path.split(" -> ", 1)[1].strip()
        raw_path = raw_path.strip('"')
        rel = Path(raw_path)
        full = root / rel
        if full.is_file() and not _is_excluded(rel) and full not in seen:
            seen.add(full)
            files.append(full)

    # 附带核心约束与索引，方便审稿对齐
    for fixed in ("AGENTS.md", "docs/CODE_INDEX.md"):
        fp = root / fixed
        if fp.is_file() and fp not in seen:
            seen.add(fp)
            files.append(fp)
    backlog_dir = root / "docs" / "backlog"
    if backlog_dir.is_dir():
        for bp in sorted(backlog_dir.glob("*.md")):
            if bp not in seen:
                seen.add(bp)
                files.append(bp)
    return files


def _collect_all_files(root: Path) -> list[Path]:
    collected: list[Path] = []
    for cur, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
        for fname in files:
            fp = Path(cur) / fname
            rel = fp.relative_to(root)
            if not _is_excluded(rel):
                collected.append(fp)
    return collected


def main() -> int:
    parser = argparse.ArgumentParser(description="生成带 MMDD-HHMM 时间戳的轻量 Code Review 压缩包")
    parser.add_argument("--src", type=Path, default=Path(__file__).resolve().parent, help="项目根目录")
    parser.add_argument("--out-dir", type=Path, default=None, help="输出目录（默认放在项目父级目录）")
    parser.add_argument("--full", action="store_true", help="打包完整项目（不含增量筛选）")
    args = parser.parse_args()

    root = args.src.resolve()
    out_dir = args.out_dir.resolve() if args.out_dir else root.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%m%d-%H%M")
    mode_tag = "full" if args.full else "review"
    out_zip = out_dir / f"{root.name}-{mode_tag}-{ts}.zip"

    files = _collect_all_files(root) if args.full else _collect_changed_files(root)
    git_status = _git_output(root, ["status", "--short"])
    git_stat = _git_output(root, ["diff", "--stat"])
    git_diff = _git_output(root, ["diff"])

    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for fp in files:
            rel = fp.relative_to(root)
            zf.write(fp, (Path(root.name) / rel).as_posix())
        if not args.full:
            zf.writestr(f"{root.name}/_review_meta/git_status.txt", git_status or "(clean)\n")
            zf.writestr(f"{root.name}/_review_meta/git_diff_stat.txt", git_stat or "(no unstaged diff)\n")
            zf.writestr(f"{root.name}/_review_meta/git_diff.patch", git_diff or "(empty)\n")

    print(f"[完成] mode={mode_tag} | 文件数={len(files)} | 输出={out_zip} ({out_zip.stat().st_size / 1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())