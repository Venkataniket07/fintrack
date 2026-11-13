"""The lock file pins every dependency the project names, and nothing floats. Reads the requirement files only."""

import re
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


def pins(path: Path) -> dict[str, str]:
    """name -> version of each `name==version` line (extras, markers and comments dropped)."""
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].split(";")[0].strip()
        if m := re.fullmatch(r"([A-Za-z0-9_.-]+)(\[[^\]]*\])?==([^\s]+)", line):
            out[m.group(1).lower().replace("_", "-")] = m.group(3)
    return out


def test_every_direct_dependency_is_locked_at_the_same_version() -> None:
    lock = pins(BACKEND / "requirements-lock.txt")
    direct = pins(BACKEND / "requirements.txt") | pins(BACKEND / "requirements-dev.txt")
    assert direct, "no direct dependencies read"
    for name, version in direct.items():
        assert lock.get(name) == version, f"{name} is {version} in the requirements but {lock.get(name)} in the lock"


def test_every_line_of_the_lock_is_an_exact_pin() -> None:
    for line in (BACKEND / "requirements-lock.txt").read_text(encoding="utf-8").splitlines():
        text = line.split(";")[0].strip()
        if text and not text.startswith("#"):
            assert re.fullmatch(r"[A-Za-z0-9_.-]+==[^\s=<>~!]+", text), f"not an exact pin: {line}"


def test_the_direct_requirements_are_exact_too() -> None:
    for name in ("requirements.txt", "requirements-dev.txt"):
        for line in (BACKEND / name).read_text(encoding="utf-8").splitlines():
            text = line.split("#")[0].strip()
            if text and not text.startswith("-r"):
                assert "==" in text, f"{name}: {text} is not pinned"
