"""The steps route and the service commit around the steps after an import. The job itself is in
test_after_import_jobs.py. Invented data."""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.repo import accounts, parties
from app.services import imports, preview


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")


def account(db: sqlite3.Connection, number: str = "XXXXXXXXXX0001", bank: str = "HDFC") -> int:
    return accounts.create_account(db, parties.get_self_party(db).id, "savings", f"Test {bank}", bank, number).id


def finished(db: sqlite3.Connection, import_id: int) -> bool:
    return db.execute('SELECT hooks_done_at FROM "import" WHERE id = ?', (import_id,)).fetchone()[0] is not None


def test_the_service_commit_still_runs_the_steps_itself(db: sqlite3.Connection, fx: dict[str, bytes],
                                                        monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.api.test_commit_service import go
    from tests.api.test_preview_service import make_account, run
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [lambda conn, import_id: True])
    r = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=make_account(db))
    assert r.steps == "done" and finished(db, r.import_id)


def test_an_unknown_import_is_404(client: TestClient) -> None:
    r = client.get("/api/imports/999/steps")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "import_not_found"


def test_it_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/imports/1/steps").status_code == 401
