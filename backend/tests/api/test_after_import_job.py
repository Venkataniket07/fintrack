"""The steps after an import run in a background worker, not in the commit request. Real threads; invented data."""

import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config
from app.repo import accounts, parties
from app.repo import imports as imports_repo
from app.services import after_import, imports, preview
from tests.api.test_imports_api import upload


@pytest.fixture(autouse=True)
def real_worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(after_import, "INLINE", False)
    yield
    assert after_import.wait_idle(30)


def account(db: sqlite3.Connection, number: str = "XXXXXXXXXX0001", bank: str = "HDFC") -> int:
    return accounts.create_account(db, parties.get_self_party(db).id, "savings", f"Test {bank}", bank, number).id


def commit(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes], name: str = "hdfc_statement.xlsx",
           acc: int | None = None) -> Any:
    token = upload(client, fx, name).json()["token"]
    r = client.post("/api/imports/commit", json={"token": token, "account_id": acc or account(db)})
    assert r.status_code == 200, r.text
    return r.json()


def steps(client: TestClient, import_id: int) -> Any:
    return client.get(f"/api/imports/{import_id}/steps")


def finished(db: sqlite3.Connection, import_id: int) -> bool:
    return db.execute('SELECT hooks_done_at FROM "import" WHERE id = ?', (import_id,)).fetchone()[0] is not None


def test_the_commit_answers_while_the_steps_are_still_running(client: TestClient, db: sqlite3.Connection,
                                                              fx: dict[str, bytes],
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    started, release = threading.Event(), threading.Event()

    def slow(conn: sqlite3.Connection, import_id: int) -> bool:
        started.set()
        return release.wait(20)

    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [slow])
    body = commit(client, db, fx)
    try:
        assert body["steps"] == "running"
        assert started.wait(20)
        assert steps(client, body["import_id"]).json() == {"status": "running"}
        assert not finished(db, body["import_id"])
    finally:
        release.set()
    assert after_import.wait_idle(30)
    assert steps(client, body["import_id"]).json() == {"status": "done"}
    assert finished(db, body["import_id"])


def test_a_step_that_failed_says_so_and_is_left_for_the_next_start(client: TestClient, db: sqlite3.Connection,
                                                                 fx: dict[str, bytes],
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[int] = []

    def later(conn: sqlite3.Connection, import_id: int) -> bool:
        ran.append(import_id)
        return True

    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: False, later])
    body = commit(client, db, fx)
    assert after_import.wait_idle(30)
    assert ran == [body["import_id"]]  # the step after the failed one still ran
    assert steps(client, body["import_id"]).json() == {"status": "failed"}
    assert imports_repo.awaiting_hooks(db) == [body["import_id"]]


def test_a_step_that_raises_does_not_stop_the_worker(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(conn: sqlite3.Connection, import_id: int) -> bool:
        raise RuntimeError("test failure")

    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [broken])
    first = commit(client, db, fx)
    assert after_import.wait_idle(30)
    assert steps(client, first["import_id"]).json() == {"status": "failed"}
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: True])
    second = commit(client, db, fx, "sbi_statement.xlsx", account(db, "XXXXXXX0001", "SBI"))
    assert after_import.wait_idle(30)
    assert steps(client, second["import_id"]).json() == {"status": "done"}


def test_two_imports_run_their_steps_one_after_the_other(client: TestClient, db: sqlite3.Connection,
                                                         fx: dict[str, bytes],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    log: list[tuple[str, int]] = []
    release = threading.Event()

    def hook(conn: sqlite3.Connection, import_id: int) -> bool:
        log.append(("start", import_id))
        release.wait(20)
        log.append(("end", import_id))
        return True

    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [hook])
    first = commit(client, db, fx)["import_id"]
    second = commit(client, db, fx, "sbi_statement.xlsx", account(db, "XXXXXXX0001", "SBI"))["import_id"]
    assert steps(client, second).json() == {"status": "running"}  # waiting its turn counts as running
    release.set()
    assert after_import.wait_idle(30)
    assert log == [("start", first), ("end", first), ("start", second), ("end", second)]


def test_an_import_undone_before_its_turn_is_skipped(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[int] = []
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: ran.append(import_id) or True])
    monkeypatch.setattr(after_import, "INLINE", True)
    body = commit(client, db, fx)
    db.execute("UPDATE \"import\" SET hooks_done_at = NULL, status = 'undone', undone_at = created_at")
    ran.clear()
    monkeypatch.setattr(after_import, "INLINE", False)
    after_import.start(body["import_id"])
    assert after_import.wait_idle(30)
    assert ran == []
    assert steps(client, body["import_id"]).json() == {"status": "done"}  # nothing is left to wait for


def test_an_import_already_waiting_is_not_queued_twice(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[int] = []
    release = threading.Event()

    def hook(conn: sqlite3.Connection, import_id: int) -> bool:
        ran.append(import_id)
        release.wait(20)
        return True

    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [hook])
    n = commit(client, db, fx)["import_id"]
    after_import.start(n)
    after_import.start(n)
    release.set()
    assert after_import.wait_idle(30)
    assert ran == [n]


def test_the_service_commit_still_runs_the_steps_itself(db: sqlite3.Connection, fx: dict[str, bytes],
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.api.test_commit_service import go
    from tests.api.test_preview_service import make_account, run
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: True])
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=make_account(db))
    assert r.steps == "done" and finished(db, r.import_id)


def test_an_unknown_import_is_404(client: TestClient) -> None:
    r = steps(client, 999)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "import_not_found"


def test_it_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/imports/1/steps").status_code == 401
