"""Numbers and dates a file or a request can carry that no bank or client writes: refused with a message, never a
bare 500. Invented data throughout."""

import logging
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.services import imports, preview
from app.services.preview import Unreadable
from tests.api.conftest import BASE
from tests.fixtures import statements as s

HEAD = b"Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
BIG = "9" * 400


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [])


def csv(*rows: str) -> bytes:
    return HEAD + "".join(r + "\n" for r in rows).encode()


def preview_csv(db: sqlite3.Connection, data: bytes) -> preview.Preview:
    return preview.preview_file(db, "a.csv", data, None, None)


@pytest.mark.parametrize("amount", [BIG, "9" * 25, "123456789012345.67"])
def test_a_generic_file_with_an_amount_past_any_account_is_unreadable(db: sqlite3.Connection, amount: str) -> None:
    with pytest.raises(Unreadable):
        preview_csv(db, csv(f"01/07/2026,TEST PAYMENT ONE,{amount},,900.00"))


def test_a_generic_file_with_a_balance_past_any_account_is_unreadable(db: sqlite3.Connection) -> None:
    with pytest.raises(Unreadable):
        preview_csv(db, csv(f"01/07/2026,TEST PAYMENT ONE,100.00,,{BIG}"))


def test_a_generic_file_reads_its_amounts_exactly(db: sqlite3.Connection) -> None:
    p = preview_csv(db, csv("01/07/2026,TEST PAYMENT ONE,100.07,,899.93", "02/07/2026,TEST PAYMENT TWO,0.29,,899.64"))
    assert (p.totals.debit_paise, p.totals.closing_paise) == (10_036, 89_964)


def test_a_profile_statement_with_an_amount_past_any_account_does_not_crash(db: sqlite3.Connection) -> None:
    rows = s.hdfc_rows()
    huge = [type(rows[0])(rows[0].d, rows[0].narr, 10**25, 0, rows[0].bal, rows[0].ref)] + rows[1:]
    try:
        p = preview.preview_file(db, "a.xlsx", s.hdfc_statement_xlsx(huge), None, None)
    except Unreadable:
        return
    assert p.balance.status == "fail"


@pytest.mark.parametrize("day", ["31/12/9999", "01/01/1989", "01/01/0100"])
def test_a_row_dated_outside_the_window_is_unreadable(db: sqlite3.Connection, day: str) -> None:
    with pytest.raises(Unreadable, match="date"):
        preview_csv(db, csv(f"{day},TEST PAYMENT ONE,100.00,,900.00"))


def test_dates_at_the_edges_of_the_window_are_kept(db: sqlite3.Connection) -> None:
    p = preview_csv(db, csv("01/01/1990,TEST PAYMENT ONE,100.00,,900.00"))
    assert p.rows == 1


def test_a_date_far_ahead_is_unreadable_but_next_month_is_kept(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(preview, "today_iso", lambda: "2026-11-13")
    assert preview_csv(db, csv("13/12/2026,TEST PAYMENT ONE,100.00,,900.00")).rows == 1
    preview.forget_all()
    with pytest.raises(Unreadable, match="date"):
        preview_csv(db, csv("14/11/2027,TEST PAYMENT ONE,100.00,,900.00"))


@pytest.mark.parametrize("path", [
    "/api/transfers?offset=" + "9" * 25,
    "/api/people/1/name-suggestions?offset=" + "9" * 25,
    "/api/transactions?offset=" + "9" * 25,
    "/api/transactions?account_id=" + "9" * 25,
    "/api/people/row-suggestions/" + "9" * 22,
    "/api/people/" + "9" * 25 + "/name-suggestions",
    "/api/people/" + "9" * 25,
    "/api/accounts/" + "9" * 25 + "/own-name/confirm",
])
def test_a_number_past_the_database_range_is_refused_not_a_500(client: TestClient, path: str) -> None:
    r = client.post(path) if path.endswith("/confirm") else client.get(path)
    assert r.status_code in (404, 422), (path, r.status_code, r.text)
    if "offset=" in path:
        assert r.status_code == 422


def test_an_overflow_in_a_body_is_a_refusal_not_a_500(client: TestClient) -> None:
    r = client.post("/api/parties/1/merge", json={"into": 10**30})
    assert r.status_code in (404, 422), r.text


@pytest.mark.usefixtures("db")
def test_an_unexpected_error_is_a_logged_500_with_a_request_id(monkeypatch: pytest.MonkeyPatch,
                                                              caplog: pytest.LogCaptureFixture) -> None:
    from app.api import accounts as accounts_api

    def boom(_: object) -> list[object]:
        raise RuntimeError("secret detail from inside")

    c = TestClient(app, base_url=BASE, raise_server_exceptions=False)
    assert c.post("/api/auth/setup", json={"password": "test-pass-phrase-1"}).status_code == 200
    monkeypatch.setattr(accounts_api.service, "list_accounts", boom)
    with caplog.at_level(logging.ERROR):
        r = c.get("/api/accounts")
    assert r.status_code == 500
    body = r.json()["detail"]
    assert body["code"] == "internal_error" and body["request_id"]
    assert "secret detail" not in r.text
    assert any(body["request_id"] in rec.getMessage() for rec in caplog.records)
    assert any(rec.exc_info for rec in caplog.records)
