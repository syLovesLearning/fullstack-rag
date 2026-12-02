"""AST-based code & backlog map generator: produces docs/CODE_INDEX.md and docs/backlog/INDEX.md."""

import ast
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent.parent
OUT_CODE = ROOT / "docs" / "CODE_INDEX.md"
BACKLOG_DIR = ROOT / "docs" / "backlog"
OUT_BACKLOG = BACKLOG_DIR / "INDEX.md"
_HTTP_METHODS = {"get", "post", "put", "delete", "patch"}


def _line_tag(path: Path, rel: str) -> str:
    n = len(path.read_text(encoding="utf-8").splitlines())
    lim = 185 if rel == "backend/src/services/rag_service.py" else 200
    return f"{n}/{lim}"


def scan_python_file(path: Path) -> tuple[str, list[str], list[str], list[tuple[str, str, str]]]:
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    raw_doc = ast.get_docstring(tree) or ""
    doc = raw_doc.splitlines()[0].strip() if raw_doc else ""
    exports: list[str] = []
    deps: set[str] = set()
    prefix = ""
    routes: list[tuple[str, str, str]] = []

    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            fn = node.value.func
            if isinstance(fn, ast.Name) and fn.id == "APIRouter":
                for kw in node.value.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
                        prefix = str(kw.value.value)
        elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                exports.append(node.name)
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    if dec.func.attr in _HTTP_METHODS and dec.args and isinstance(dec.args[0], ast.Constant):
                        sub = str(dec.args[0].value)
                        routes.append((dec.func.attr.upper(), f"{prefix}{sub}", node.name))
        elif isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("src."):
            deps.add(node.module)
    return doc, exports, sorted(deps), routes


def scan_frontend_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".vue":
        return [path.stem]
    return re.findall(r"export\s+(?:async\s+)?(?:function|interface|type|class|const)\s+(\w+)", text)


def scan_test_file(path: Path) -> tuple[int, str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    raw_doc = ast.get_docstring(tree) or ""
    doc = raw_doc.splitlines()[0].strip() if raw_doc else path.stem
    count = sum(
        1 for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test_")
    )
    return count, doc


def generate_backlog_index() -> None:
    if not BACKLOG_DIR.is_dir():
        return
    rows = [
        "# BACKLOG INDEX — 任务单与缺陷修订单总览（自动生成）",
        "",
        "> 勿手动编辑。运行 `python scripts/gen_code_index.py` 或 `python scripts/verify.py` 自动刷新。",
        "> 命名规范：新功能单 `0xx-kebab-name.md`；契约/跨模块缺陷单 `fix-0xx-short-name.md`。",
        "",
        "| 文件 | 状态 | 标题摘要 |",
        "| :--- | :--- | :--- |",
    ]
    for md in sorted(BACKLOG_DIR.glob("*.md")):
        if md.name in ("_TEMPLATE.md", "INDEX.md"):
            continue
        txt = md.read_text(encoding="utf-8")
        title_m = re.search(r"^#\s+(.+)$", txt, re.M)
        status_m = re.search(r"^[-*]\s*\*\*状态\*\*[：:]\s*(.+)$", txt, re.M)
        title = title_m.group(1).strip() if title_m else md.stem
        status = status_m.group(1).strip() if status_m else "Unknown"
        rows.append(f"| `{md.name}` | {status} | {title} |")
    OUT_BACKLOG.write_text("\n".join(rows) + "\n", encoding="utf-8")


def main() -> None:
    all_routes: list[tuple[str, str, str, str]] = []
    lines = [
        "# CODE_INDEX.md — Auto-Generated Structural Map (Agent-Readable)",
        "",
        "> Do NOT edit manually. Run `python scripts/gen_code_index.py` after file/symbol changes.",
        "",
        "## 1. Backend Modules (`backend/src/`)",
        "",
        "| File | Lines | Exports | Internal Deps | Summary |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for py_file in sorted((ROOT / "backend" / "src").rglob("*.py")):
        if py_file.name == "__init__.py":
            continue
        rel = py_file.relative_to(ROOT).as_posix()
        doc, exports, deps, routes = scan_python_file(py_file)
        for m, p, fn in routes:
            all_routes.append((m, p, f"{py_file.name}:{fn}", rel))
        lines.append(
            f"| `{rel}` | `{_line_tag(py_file, rel)}` | {', '.join(exports) or '-'} | {', '.join(deps) or '-'} | {doc or '-'} |"
        )

    lines.extend(["", "## 2. Registered HTTP Routes", "", "| Method | Path | Handler |", "| :--- | :--- | :--- |"])
    for m, p, h, _ in all_routes:
        lines.append(f"| `{m}` | `{p}` | `{h}` |")

    lines.extend(["", "## 3. Frontend Modules (`frontend/src/`)", "", "| File | Lines | Exports / Component |", "| :--- | :--- | :--- |"])
    for fe_file in sorted((ROOT / "frontend" / "src").rglob("*")):
        if fe_file.suffix not in (".ts", ".vue"):
            continue
        rel = fe_file.relative_to(ROOT).as_posix()
        exports = scan_frontend_file(fe_file)
        lines.append(f"| `{rel}` | `{_line_tag(fe_file, rel)}` | {', '.join(exports) or '-'} |")

    lines.extend(["", "## 4. Automated Test Suite (`backend/tests/`)", "", "| Test File | Cases | Scope / Spec |", "| :--- | :--- | :--- |"])
    for tf in sorted((ROOT / "backend" / "tests").glob("test_*.py")):
        rel = tf.relative_to(ROOT).as_posix()
        cnt, doc = scan_test_file(tf)
        lines.append(f"| `{rel}` | `{cnt}` | {doc} |")

    OUT_CODE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    generate_backlog_index()
    print(f"Generated {OUT_CODE} and {OUT_BACKLOG}")


if __name__ == "__main__":
    main()
