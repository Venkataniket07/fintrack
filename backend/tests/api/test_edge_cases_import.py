"""Rarer layouts through preview and commit (task 13.3): newest-first files, rows of a day listed the other
way, and the same rows imported again in another order. Invented data throughout."""

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from app import config
from app.repo import transactions
from app.services import imports, preview
from tests.api.test_commit_service import go
from tests.api.test_preview_service import make_account, run
from tests.fixtures import statements as s
from tests.repo.conftest import count

FILES = ["hdfc_same_day.xlsx", "hdfc_same_day_desc.xlsx", "hdfc_same_day_days_desc.xlsx"]


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [])


def stored(db: sqlite3.Connection, acc: int) -> list[tuple[str, int, int | None]]:
    """(date, signed change, balance) in the order the app shows rows: by date, then id."""
    return [(t.txn_date, t.amount_paise if t.direction == "credit" else -t.amount_paise, t.balance_paise)
            for t in transactions.list_transactions(db, acc)]


@pytest.mark.parametrize("name", FILES)
def test_each_listing_passes_the_balance_check(db: sqlite3.Connection, fx: dict[str, bytes], name: str) -> None:
    p = run(db, fx, name)
    assert (p.balance.status, p.balance.problem_count, p.balance.breaks) == ("pass", 0, ())
    assert p.rows == 7 and (p.totals.opening_paise, p.totals.closing_paise) == (s.EDGE_OPENING, s.same_day_rows()[-1].bal)


@pytest.mark.parametrize("name", FILES)
def test_rows_are_stored_in_an_order_that_chains_by_date_then_id(db: sqlite3.Connection, fx: dict[str, bytes],
                                                                name: str) -> None:
    acc = make_account(db)
    go(db, run(db, fx, name).token, account_id=acc)
    rows = stored(db, acc)
    balance = s.EDGE_OPENING
    for _, change, bal in rows:
        balance += change
        assert balance == bal  # the running balance reads right on screen
    assert [(d, bal) for d, _, bal in rows] == [(r.d.isoformat(), r.bal) for r in s.same_day_rows()]


def test_file_row_numbers_point_back_at_the_row_as_written(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    written = s.newest_day_first(s.same_day_rows())
    page = preview.preview_rows(run(db, fx, "hdfc_same_day_days_desc.xlsx").token, 0, 1000, False)
    assert sorted(r.file_row for r in page.rows) == list(range(1, 8))
    for r in page.rows:
        src = written[r.file_row - 1]
        assert (r.txn_date, r.narration, r.amount_paise, r.balance_paise) == \
               (src.d.isoformat(), src.narr, src.dr or src.cr, src.bal)


def test_the_same_rows_listed_another_way_are_all_duplicates(db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = make_account(db)
    first = go(db, run(db, fx, FILES[0]).token, account_id=acc)
    assert (first.rows_new, first.rows_duplicate) == (7, 0)
    for name in FILES[1:] + ["hdfc_one_day_desc.xlsx"]:
        again = go(db, run(db, fx, name).token, account_id=acc)
        assert again.rows_new == 0 and again.rows_duplicate == again.rows
    assert count(db, "transaction") == 7  # the equal payments are two rows each, not merged


def test_a_wrong_balance_in_a_day_listed_the_other_way_names_the_file_rows(db: sqlite3.Connection) -> None:
    rows = s.newest_day_first(s.same_day_rows())
    rows[2] = replace(rows[2], bal=rows[2].bal + 100)  # the refund, written third
    p = preview.preview_file(db, "x.xlsx", s.edge_xlsx(rows), None, None)
    assert p.balance.status == "fail"
    assert sorted(b.row for b in p.balance.breaks) == [2, 3]  # the refund and the payment that no longer follows it
    page = preview.preview_rows(p.token, 0, 1000, True)
    assert sorted(r.file_row for r in page.rows) == [2, 3]
