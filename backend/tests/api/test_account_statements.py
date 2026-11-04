"""What the accounts list says of each account's statements: the dates they cover, whether their balance checks
passed, and whether the account is behind the others. All data is invented."""

import hashlib
import sqlite3
from typing import Any

from fastapi.testclient import TestClient

from app.services import accounts as service
from tests.repo.conftest import add_account

NOW = "2026-01-01T00:00:00+00:00"


def statement(db: sqlite3.Connection, account: int, start: str | None, end: str | None, check: str = "pass",
              accepted: bool = False, status: str = "active") -> int:
    """An import of `account` covering start to end, with the balance check's result."""
    breaks = 0 if check != "fail" else 2
    key = hashlib.sha256(f"{account}{start}{end}{check}{status}".encode()).hexdigest()
    cur = db.execute(
        'INSERT INTO "import" (account_id, bank, bank_source, bank_confidence, file_name, file_hash, file_type,'
        " rows_new, rows_duplicate, balance_check, balance_breaks, breaks_accepted, status, period_from, period_to,"
        " created_at, undone_at) VALUES (?, 'hdfc', 'detected', 90, 'a.xlsx', ?, 'xlsx', 0, 0, ?, ?, ?, ?, ?, ?, ?, ?)",
        (account, key, check, breaks, int(accepted), status, start, end, NOW, NOW if status == "undone" else None))
    assert cur.lastrowid is not None
    return cur.lastrowid


def listed(client: TestClient) -> dict[int, dict[str, Any]]:
    r = client.get("/api/accounts")
    assert r.status_code == 200, r.text
    return {a["id"]: a["statements"] for a in r.json()}


def test_an_account_with_no_statement_has_none(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    assert listed(client)[acc] is None


def test_the_dates_run_from_the_first_statement_to_the_last(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-02-01", "2026-02-28")
    statement(db, acc, "2026-01-01", "2026-01-31")
    assert listed(client)[acc] == {
        "period_from": "2026-01-01", "period_to": "2026-02-28", "balance_check": "pass", "behind": False}


def test_an_undone_statement_and_one_without_dates_are_not_counted(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-01-01", "2026-01-31", status="undone")
    statement(db, acc, None, None)
    assert listed(client)[acc] is None
    statement(db, acc, "2026-03-01", "2026-03-31")
    got = listed(client)[acc]
    assert got is not None and (got["period_from"], got["period_to"]) == ("2026-03-01", "2026-03-31")


def test_a_failed_check_is_said_and_beats_a_pass(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-01-01", "2026-01-31")
    statement(db, acc, "2026-02-01", "2026-02-28", check="fail")
    got = listed(client)[acc]
    assert got is not None and got["balance_check"] == "fail"


def test_a_check_that_was_not_run_is_not_a_pass(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-01-01", "2026-01-31")
    statement(db, acc, "2026-02-01", "2026-02-28", check="not_run")
    got = listed(client)[acc]
    assert got is not None and got["balance_check"] == "not_run"


def test_breaks_the_user_accepted_are_said_so_and_are_not_a_pass(client: TestClient, db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-01-01", "2026-01-31", check="fail", accepted=True)
    got = listed(client)[acc]
    assert got is not None and got["balance_check"] == "accepted"


def test_an_account_is_behind_when_its_last_statement_ends_over_14_days_before_the_newest(
        client: TestClient, db: sqlite3.Connection) -> None:
    a, b, c = add_account(db), add_account(db, name="Test Two"), add_account(db, name="Test Three")
    statement(db, a, "2025-11-01", "2026-10-27")
    statement(db, b, "2025-11-01", "2026-09-30")
    statement(db, c, "2025-11-01", "2026-10-25")
    got = listed(client)
    assert [got[a]["behind"], got[b]["behind"], got[c]["behind"]] == [False, True, False]  # type: ignore[index]


def test_fourteen_days_behind_is_not_yet_behind(client: TestClient, db: sqlite3.Connection) -> None:
    a, b, c = add_account(db), add_account(db, name="Test Two"), add_account(db, name="Test Three")
    statement(db, a, "2026-10-01", "2026-10-29")
    statement(db, b, "2026-10-01", "2026-10-15")  # 14 days before
    statement(db, c, "2026-10-01", "2026-10-14")  # 15 days before
    got = listed(client)
    assert [got[b]["behind"], got[c]["behind"]] == [False, True]  # type: ignore[index]


def test_an_account_with_no_statement_does_not_set_the_newest_date(client: TestClient, db: sqlite3.Connection) -> None:
    a = add_account(db)
    add_account(db, "cash", "Test Cash", None)
    statement(db, a, "2026-01-01", "2026-01-31")
    got = listed(client)[a]
    assert got is not None and got["behind"] is False


def test_a_saved_account_comes_back_with_its_statements(client: TestClient, db: sqlite3.Connection) -> None:
    a = client.post("/api/accounts", json={"kind": "savings", "name": "Test One", "bank": "hdfc"}).json()["id"]
    statement(db, a, "2026-01-01", "2026-01-31")
    r = client.patch(f"/api/accounts/{a}", json={"name": "Test Renamed"})
    assert r.status_code == 200 and r.json()["statements"]["period_to"] == "2026-01-31"


def test_the_service_gives_the_same(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    statement(db, acc, "2026-01-01", "2026-01-31")
    view = service.list_accounts(db)[0]
    assert view.statements is not None and view.statements.period_to == "2026-01-31"
