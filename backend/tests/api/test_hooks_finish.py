"""The steps after an import are recorded as finished, and a job is added at startup for an import they were cut short
on. Invented data."""

import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.repo import imports as imports_repo
from app.repo.db import MIGRATIONS, connect
from app.services import after_import, imports, preview
from app.services.imports import CommitRequest
from tests.api.test_preview_service import make_account, run
from tests.repo.conftest import add_account


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")


class Hooks:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, fail: bool = False) -> None:
        self.calls: list[int] = []
        self.fail = fail
        monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [self.hook])

    def hook(self, _: sqlite3.Connection, import_id: int) -> bool:
        self.calls.append(import_id)
        return not self.fail


def finished(db: sqlite3.Connection, import_id: int) -> bool:
    return db.execute('SELECT hooks_done_at FROM "import" WHERE id = ?', (import_id,)).fetchone()[0] is not None


def an_import(db: sqlite3.Connection, fx: dict[str, bytes]) -> int:
    p = run(db, fx, "hdfc_statement.xlsx")
    return imports.commit(db, CommitRequest(p.token, make_account(db))).import_id


def test_a_commit_whose_steps_all_finished_records_it(db: sqlite3.Connection, fx: dict[str, bytes],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = Hooks(monkeypatch)
    n = an_import(db, fx)
    assert hooks.calls == [n] and finished(db, n)
    assert after_import.resume_pending(db) == 0


def test_a_step_that_failed_leaves_the_import_for_the_next_start(db: sqlite3.Connection, fx: dict[str, bytes],
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    hooks = Hooks(monkeypatch, fail=True)
    n = an_import(db, fx)
    assert not finished(db, n) and imports_repo.awaiting_hooks(db) == [n]
    hooks.fail = False
    assert after_import.resume_pending(db) == 1
    assert hooks.calls == [n] and not finished(db, n)  # a job is added; it runs the steps when a worker takes it


def test_every_step_runs_even_when_an_earlier_one_failed(db: sqlite3.Connection, fx: dict[str, bytes],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def first(*_: object) -> bool:
        seen.append("first")
        return False

    def second(*_: object) -> bool:
        seen.append("second")
        return True

    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [first, second])
    n = an_import(db, fx)
    assert seen == ["first", "second"] and not finished(db, n)


def test_an_import_cut_short_after_its_commit_is_finished_by_a_worker_after_startup(
        db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    n = an_import(db, fx)
    db.execute('UPDATE "import" SET hooks_done_at = NULL WHERE id = ?', (n,))  # the process died before the record
    hooks = Hooks(monkeypatch)
    with TestClient(app):
        end = time.monotonic() + 30
        while not finished(db, n) and time.monotonic() < end:
            time.sleep(0.05)
    assert hooks.calls == [n] and finished(db, n)


def test_an_undone_import_is_not_run_again(db: sqlite3.Connection, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    n = an_import(db, fx)
    db.execute("UPDATE \"import\" SET hooks_done_at = NULL, status = 'undone', undone_at = created_at WHERE id = ?", (n,))
    hooks = Hooks(monkeypatch)
    assert after_import.resume_pending(db) == 0 and hooks.calls == []


def test_a_failure_to_record_does_not_fail_the_commit(db: sqlite3.Connection, fx: dict[str, bytes],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    Hooks(monkeypatch)

    def broken(*_: object) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(imports_repo, "mark_hooks_done", broken)
    n = an_import(db, fx)
    assert not finished(db, n)


def test_migration_017_takes_imports_already_made_as_finished(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for f in MIGRATIONS.glob("*.sql"):
        if f.name < "017":
            (folder / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v16.db")
    old = connect(path, migrations_dir=folder)
    acc = add_account(old)
    old.execute(
        'INSERT INTO "import" (account_id, bank, bank_source, file_name, file_hash, file_type, rows_new, rows_duplicate,'
        " balance_check, balance_breaks, status, created_at) VALUES (?, 'hdfc', 'detected', 'a.xlsx', ?, 'xlsx', 0, 0,"
        " 'not_run', 0, 'active', '2026-01-01T00:00:00+00:00')", (acc, "a" * 64))
    old.commit()
    old.close()
    conn = connect(path)
    try:
        assert conn.execute('SELECT hooks_done_at FROM "import"').fetchone()[0] == "2026-01-01T00:00:00+00:00"
        assert imports_repo.awaiting_hooks(conn) == []
    finally:
        conn.close()
