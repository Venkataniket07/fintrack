"""The after-import and after-undo steps run in one named order, set in one place."""

import subprocess
import sys
from pathlib import Path

import pytest

from app.services import counterparties, hooks, imports, links, recurring, transfers

BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [])
    monkeypatch.setattr(imports, "POST_UNDO_HOOKS", [])


def test_install_sets_the_documented_order(empty: None) -> None:
    hooks.install()
    assert imports.POST_IMPORT_HOOKS == [
        counterparties.after_import, links.after_import, transfers.after_import, recurring.after_import]
    assert imports.POST_UNDO_HOOKS == [transfers.after_undo, recurring.after_undo]


def test_installing_twice_does_not_double_a_step(empty: None) -> None:
    hooks.install()
    hooks.install()
    assert len(imports.POST_IMPORT_HOOKS) == 4 and len(imports.POST_UNDO_HOOKS) == 2


def test_the_party_step_comes_first(empty: None) -> None:
    hooks.install()
    assert imports.POST_IMPORT_HOOKS[0] is counterparties.after_import


def test_importing_the_services_alone_registers_nothing() -> None:
    code = (
        "from app.services import counterparties, imports, links, recurring, transfers\n"
        "print(len(imports.POST_IMPORT_HOOKS), len(imports.POST_UNDO_HOOKS))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["0", "0"]


def test_the_app_installs_them() -> None:
    code = (
        "import app.main\n"
        "from app.services import imports\n"
        "print(len(imports.POST_IMPORT_HOOKS), len(imports.POST_UNDO_HOOKS))\n"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True, check=True)
    assert out.stdout.split() == ["4", "2"]
