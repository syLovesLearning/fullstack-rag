import argparse
import os
import re
import zipfile
from pathlib import Path

# 需要排除的目录名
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

# 需要排除的文件名与后缀
EXCLUDE_FILES = {
    ".env",
    ".env.local",
    ".env.product",
    "yarn.lock",
    ".DS_Store",
    "Thumbs.db",
    "migrate_from_mac.py",
}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".pyd", ".log", ".zip"}


def get_next_version_zip(out_dir: Path, prefix: str) -> Path:
    """自动扫描输出目录，生成递增版本号文件名（如 fullstack-rag-v1.zip）"""
    pattern = re.compile(rf"^{re.escape(prefix)}-v(\d+)\.zip$")
    max_ver = 0
    for f in out_dir.glob(f"{prefix}-v*.zip"):
        m = pattern.match(f.name)
        if m:
            max_ver = max(max_ver, int(m.group(1)))
    return out_dir / f"{prefix}-v{max_ver + 1}.zip"


def pack_project(source_dir: Path, out_zip: Path, top_folder_name: str) -> None:
    file_count = 0
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(source_dir):
            # 原地过滤排除目录，避免 os.walk 深入遍历 node_modules / .venv
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]

            root_path = Path(root)
            for fname in files:
                if fname in EXCLUDE_FILES or Path(fname).suffix.lower() in EXCLUDE_SUFFIXES:
                    continue

                full_path = root_path / fname
                # 跳过正在生成的目标 zip 自身
                if full_path.resolve() == out_zip.resolve():
                    continue

                rel_path = full_path.relative_to(source_dir)
                arcname = Path(top_folder_name) / rel_path
                zf.write(full_path, arcname.as_posix())
                file_count += 1

    size_kb = out_zip.stat().st_size / 1024
    print(f"[完成] 共打包 {file_count} 个文件 -> {out_zip} ({size_kb:.1f} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="排除本地依赖与敏感配置后打包项目为 ZIP")
    parser.add_argument(
        "--src",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="要打包的项目根目录（默认脚本所在目录）",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="输出 zip 的目录（默认放在项目父级目录，避免污染当前项目）",
    )
    parser.add_argument(
        "--prefix",
        type=str,
        default=None,
        help="压缩包前缀名（默认使用项目文件夹名）",
    )
    parser.add_argument(
        "--top-dir",
        type=str,
        default=None,
        help="压缩包内的顶层文件夹名（默认与项目文件夹名一致）",
    )
    args = parser.parse_args()

    src_dir = args.src.resolve()
    if not src_dir.is_dir():
        raise FileNotFoundError(f"项目目录不存在: {src_dir}")

    out_dir = args.out_dir.resolve() if args.out_dir else src_dir.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    prefix = args.prefix or src_dir.name
    top_dir = args.top_dir or src_dir.name
    out_zip = get_next_version_zip(out_dir, prefix)

    pack_project(src_dir, out_zip, top_dir)


if __name__ == "__main__":
    main()
