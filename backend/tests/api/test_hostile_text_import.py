"""Text a file can carry that is far longer than any bank writes: cut at parse, flagged for the user, and never
parsed while the write transaction is open. Invented data throughout."""

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from app import checks, config
from app.repo import parties
from app.services import imports, preview
from app.services.people import NAME_MAX
from tests.api.test_commit_service import go
from tests.fixtures import statements as s


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")


def statement(*narrations: str) -> bytes:
    rows = s._build(1_000_000, [(date(2026, 7, 1 + i), n, 10_000, 0) for i, n in enumerate(narrations)])
    return s.hdfc_xlsx(rows)


def held(db: sqlite3.Connection, *narrations: str) -> preview.Preview:
    return preview.preview_file(db, "a.xlsx", statement(*narrations), None, None)


def test_a_narration_past_the_limit_is_cut_and_flagged(db: sqlite3.Connection) -> None:
    long = "UPI-TEST SHOP ONE-" + "X" * 5_000
    p = held(db, long, "UPI-TEST SHOP TWO-PAYMENT")
    rows = {r.file_row: r for r in preview.preview_rows(p.token, 0, 10, False).rows}
    assert len(rows[1].narration) == checks.MAX_NARRATION
    assert rows[1].narration == long[:checks.MAX_NARRATION]
    assert "long-narration" in rows[1].flags
    assert rows[2].narration == "UPI-TEST SHOP TWO-PAYMENT" and rows[2].flags == ()


def test_a_narration_at_the_limit_is_kept_whole(db: sqlite3.Connection) -> None:
    exact = "UPI-TEST SHOP ONE-" + "X" * (checks.MAX_NARRATION - 18)
    p = held(db, exact)
    (row,) = preview.preview_rows(p.token, 0, 10, False).rows
    assert row.narration == exact and row.flags == ()


def test_the_cut_row_is_stored_cut_with_its_flag(db: sqlite3.Connection) -> None:
    p = held(db, "UPI-TEST SHOP ONE-" + "X" * 5_000)
    r = go(db, p.token, new_account=imports.NewAccountRequest("savings", "Test Account"))
    n, flags = db.execute('SELECT length(t.narration), t.flags FROM "transaction" t JOIN import_transaction i'
                          ' ON i.transaction_id = t.id WHERE i.import_id = ?', (r.import_id,)).fetchone()
    assert n == checks.MAX_NARRATION and "long-narration" in flags


def test_a_payee_made_from_a_long_name_is_cut_at_the_name_limit(db: sqlite3.Connection) -> None:
    p = held(db, "UPI-" + "ZED " * 200 + "-TEST1@OKAXIS-UBIN0000001-428157026997-PAYMENT")
    go(db, p.token, new_account=imports.NewAccountRequest("savings", "Test Account"))
    names = [r[0] for r in db.execute("SELECT name FROM party WHERE kind != 'self'")]
    assert names and all(len(n) <= NAME_MAX for n in names)
    assert not parties.list_vpa_aliases(db) == []  # the row still resolved to a payee, by its UPI ID


def test_narrations_are_parsed_before_the_write_transaction_opens(db: sqlite3.Connection,
                                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    open_during_parse: list[bool] = []
    real = imports.parse

    def watched(text: str):
        open_during_parse.append(db.in_transaction)
        return real(text)

    monkeypatch.setattr(imports, "parse", watched)
    p = held(db, "UPI-TEST SHOP ONE-PAYMENT", "UPI-TEST SHOP TWO-PAYMENT")
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [])
    go(db, p.token, new_account=imports.NewAccountRequest("savings", "Test Account"))
    assert open_during_parse == [False, False]
