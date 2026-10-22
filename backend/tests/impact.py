"""Pick the tests a change can affect, so you don't run the whole suite.

    python -m tests.impact app/sheets.py banks/sbi.yaml        # list test files
    python -m tests.impact --run app/money.py                  # list and run them
    python -m tests.impact --since 30 --run                    # files edited in the last 30 minutes

A test file is picked when it imports (directly or through other modules) a changed file. conftest.py
counts as imported by every test, so editing fixtures picks everything. `tests/real/` is never picked;
run it with `tasks.ps1 test-real`. Paths are relative to backend/ or to the project root.
"""
import argparse
import ast
import subprocess
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOTS = ("app", "tests")

# Data files that code reads at run time: path prefix -> module that reads it.
DATA_READERS = {"banks/": "app.sheets", "categories.yaml": "app.categorize", "schema.sql": "app.repo.db"}


def module_name(path: Path) -> str | None:
    rel = path.relative_to(BACKEND).with_suffix("")
    if rel.parts[0] not in ROOTS:
        return None
    parts = rel.parts[:-1] if rel.name == "__init__" else rel.parts
    return ".".join(parts)


def source_files() -> dict[str, Path]:
    found: dict[str, Path] = {}
    for root in ROOTS:
        for p in (BACKEND / root).rglob("*.py"):
            name = module_name(p)
            if name and "__pycache__" not in p.parts:
                found[name] = p
    return found


def imports_of(path: Path, name: str, known: set[str]) -> set[str]:
    """Modules in `known` that this file imports."""
    pkg = name if path.name == "__init__.py" else name.rpartition(".")[0]
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            bases = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                up = pkg.split(".")[: len(pkg.split(".")) - (node.level - 1)]
                base = ".".join(up + ([base] if base else []))
            bases = [base] + [f"{base}.{a.name}" for a in node.names]
        else:
            continue
        out.update(b for b in bases if b in known)
    return out


def build_graph() -> tuple[dict[str, Path], dict[str, set[str]]]:
    files = source_files()
    known = set(files)
    users: dict[str, set[str]] = {n: set() for n in files}  # module -> modules that import it
    for name, path in files.items():
        for dep in imports_of(path, name, known):
            if dep != name:
                users[dep].add(name)
    for name in files:  # pytest loads conftest.py for every test under it
        if name.startswith("tests.") and not name.endswith("conftest"):
            users["tests.conftest"].add(name)
    return files, users


def changed_modules(paths: list[Path], files: dict[str, Path]) -> set[str]:
    hit: set[str] = set()
    for p in paths:
        rel = p.resolve().relative_to(BACKEND).as_posix()
        for prefix, module in DATA_READERS.items():
            if rel.startswith(prefix) and module in files:
                hit.add(module)
        name = module_name(p.resolve()) if p.suffix == ".py" else None
        if name in files:
            hit.add(name)
    return hit


def affected_tests(paths: list[Path]) -> list[Path]:
    files, users = build_graph()
    todo = list(changed_modules(paths, files))
    seen = set(todo)
    while todo:
        for user in users[todo.pop()]:
            if user not in seen:
                seen.add(user)
                todo.append(user)
    tests = [
        files[n] for n in seen
        if n.startswith("tests.") and files[n].name.startswith("test_") and "real" not in files[n].parts
    ]
    return sorted(tests)


def resolve(arg: str) -> Path:
    for base in (BACKEND, BACKEND.parent, Path.cwd()):
        if (base / arg).exists():
            return base / arg
    raise SystemExit(f"not found: {arg}")


def edited_since(minutes: float) -> list[Path]:
    cutoff = time.time() - minutes * 60
    found = [p for root in (*ROOTS, "banks") for p in (BACKEND / root).rglob("*") if p.is_file()]
    return [p for p in found if "__pycache__" not in p.parts and p.stat().st_mtime >= cutoff]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--since", type=float, metavar="MINUTES", help="use files edited in the last N minutes")
    ap.add_argument("--run", action="store_true", help="run the picked tests with pytest")
    args = ap.parse_args(argv)

    paths = [resolve(a) for a in args.paths] + (edited_since(args.since) if args.since else [])
    if not paths:
        ap.error("give changed files or --since")
    tests = affected_tests(paths)
    if not tests:
        print("no tests import the changed files")
        return 0
    rels = [t.relative_to(BACKEND).as_posix() for t in tests]
    print("\n".join(rels))
    if not args.run:
        return 0
    return subprocess.call([sys.executable, "-m", "pytest", "-q", *rels], cwd=BACKEND)


if __name__ == "__main__":
    raise SystemExit(main())
