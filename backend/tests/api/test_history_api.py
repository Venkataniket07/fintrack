"""Import history, statement coverage, the stored file and its deletion (task 5.6). Invented data."""

import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config
from app.repo import accounts, parties, transactions
from app.repo.transactions import NewImport, NewTxn
from app.services import preview
from tests.fixtures import statements as s
from tests.fixtures.make import PW

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    return tmp_path / "uploads"


def error(r: Any) -> dict[str, str]:
    assert isinstance(r.json()["detail"], dict), r.text
    return r.json()["detail"]


def savings(db: sqlite3.Connection, number: str | None = "XXXXXXXXXX0001", name: str = "Test Savings") -> int:
    return accounts.create_account(db, parties.get_self_party(db).id, "savings", name, "HDFC", number).id


def import_file(client: TestClient, fx: dict[str, bytes], account_id: int, name: str = "hdfc_statement.xlsx") -> dict[str, Any]:
    token = client.post("/api/imports/preview", files={"file": (name, fx[name])}).json()["token"]
    r = client.post("/api/imports/commit", json={"token": token, "account_id": account_id})
    assert r.status_code == 200, r.text
    return r.json()


def stored(uploads: Path) -> list[str]:
    return sorted(p.name for p in uploads.iterdir()) if uploads.exists() else []


# --- GET /api/imports ---

def test_the_history_starts_empty(client: TestClient) -> None:
    r = client.get("/api/imports")
    assert r.status_code == 200 and r.json() == []


def test_the_history_lists_imports_newest_first(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = savings(db)
    first = import_file(client, fx, acc, "hdfc_statement.xlsx")
    second = import_file(client, fx, acc, "hdfc.pdf")
    got = client.get("/api/imports").json()
    assert [i["id"] for i in got] == [second["import_id"], first["import_id"]]
    new, old = got
    assert (old["file_name"], old["file_type"], old["bank"], old["account_id"], old["account_name"]) == (
        "hdfc_statement.xlsx", "xlsx", "HDFC", acc, "Test Savings")
    assert (old["period_from"], old["period_to"]) == ("2026-07-01", "2026-09-30")
    assert (old["rows_new"], old["rows_duplicate"], old["balance_check"], old["breaks_accepted"], old["status"]) == (
        first["rows_new"], 0, "pass", False, "active")
    assert (new["file_type"], new["rows_new"], new["rows_duplicate"]) == ("pdf", 0, second["rows"])  # shares the rows
    assert old["file_stored"] is True and isinstance(old["file_size"], int) and old["file_deleted_at"] is None


def test_the_history_shows_an_accepted_failed_check(client: TestClient, db: sqlite3.Connection, hdfc_rows: list[s.Row]) -> None:
    rows = list(hdfc_rows)
    rows[3] = replace(rows[3], bal=rows[3].bal + 100)
    token = client.post("/api/imports/preview", files={"file": ("x.xlsx", s.hdfc_statement_xlsx(rows))}).json()["token"]
    client.post("/api/imports/commit", json={"token": token, "account_id": savings(db), "accept_breaks": True})
    item = client.get("/api/imports").json()[0]
    assert (item["balance_check"], item["balance_breaks"], item["breaks_accepted"]) == ("fail", 2, True)


def test_a_file_missing_from_disk_is_not_stored(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                isolated: Path) -> None:
    import_file(client, fx, savings(db))
    for f in isolated.iterdir():
        f.unlink()  # removed by hand, outside the app
    assert client.get("/api/imports").json()[0]["file_stored"] is False


def test_an_undone_import_is_listed_as_undone(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    done = import_file(client, fx, savings(db))
    db.execute('UPDATE "import" SET status = \'undone\', undone_at = \'2026-10-22T00:00:00+00:00\' WHERE id = ?',
               (done["import_id"],))
    item = client.get("/api/imports").json()[0]
    assert (item["status"], item["undone_at"]) == ("undone", "2026-10-22T00:00:00+00:00") and item["file_stored"] is True


def test_an_import_from_before_files_were_kept(client: TestClient, db: sqlite3.Connection) -> None:
    acc = savings(db)
    transactions.insert_import(db, NewImport(acc, "HDFC", "detected", 90, "old.xlsx", "a" * 64, "xlsx"),
                               [NewTxn("2026-01-05", "debit", 100, 900, "UPI-TEST ONE", None)])
    item = client.get("/api/imports").json()[0]
    assert (item["file_stored"], item["file_size"], item["period_from"], item["period_to"]) == (False, None, None, None)


# --- GET /api/imports/{id}/file ---

def test_the_stored_file_downloads_as_an_attachment(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = savings(db)
    for name, mime in [("hdfc_statement.xlsx", XLSX), ("hdfc.pdf", "application/pdf")]:
        done = import_file(client, fx, acc, name)
        r = client.get(f"/api/imports/{done['import_id']}/file")
        assert r.status_code == 200 and r.content == fx[name]
        assert r.headers["content-type"].split(";")[0] == mime
        assert r.headers["content-disposition"].startswith("attachment") and name in r.headers["content-disposition"]
        assert r.headers["x-content-type-options"] == "nosniff"


def test_a_locked_pdf_downloads_as_uploaded(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    token = client.post("/api/imports/preview", files={"file": ("l.pdf", fx["hdfc_locked.pdf"])},
                        data={"password": PW}).json()["token"]
    done = client.post("/api/imports/commit", json={"token": token, "account_id": savings(db)}).json()
    assert client.get(f"/api/imports/{done['import_id']}/file").content == fx["hdfc_locked.pdf"]


def test_download_of_an_unknown_import_is_a_404(client: TestClient) -> None:
    r = client.get("/api/imports/999/file")
    assert r.status_code == 404 and error(r)["code"] == "import_not_found"


def test_download_without_a_stored_file_is_a_410(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                 isolated: Path) -> None:
    done = import_file(client, fx, savings(db))
    for f in isolated.iterdir():
        f.unlink()
    r = client.get(f"/api/imports/{done['import_id']}/file")
    assert r.status_code == 410 and error(r)["code"] == "file_not_stored"


def test_download_of_an_old_import_is_a_410(client: TestClient, db: sqlite3.Connection) -> None:
    imp = transactions.insert_import(db, NewImport(savings(db), "HDFC", "detected", 90, "old.xlsx", "a" * 64, "xlsx"),
                                     [NewTxn("2026-01-05", "debit", 100, 900, "UPI-TEST ONE", None)])
    assert client.get(f"/api/imports/{imp.import_id}/file").status_code == 410


# --- DELETE /api/imports/{id}/file ---

def test_deleting_needs_confirmation(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes], isolated: Path) -> None:
    done = import_file(client, fx, savings(db))
    for query in ("", "?confirm=false"):
        r = client.delete(f"/api/imports/{done['import_id']}/file{query}")
        assert r.status_code == 400 and error(r)["code"] == "confirmation_required"
    assert len(stored(isolated)) == 1 and client.get("/api/imports").json()[0]["file_stored"] is True


def test_deleting_removes_the_file_and_keeps_the_rows(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                      isolated: Path) -> None:
    done = import_file(client, fx, savings(db))
    before = list(db.execute('SELECT * FROM "transaction" ORDER BY id'))
    r = client.delete(f"/api/imports/{done['import_id']}/file?confirm=true")
    assert r.status_code == 200 and r.json() == {"imports_marked": 1, "file_removed": True}
    assert stored(isolated) == [] and list(db.execute('SELECT * FROM "transaction" ORDER BY id')) == before
    item = client.get("/api/imports").json()[0]
    assert item["file_stored"] is False and item["file_deleted_at"] and item["rows_new"] == done["rows_new"]
    assert client.get(f"/api/imports/{done['import_id']}/file").status_code == 410


def test_deleting_covers_every_import_of_that_file(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                   isolated: Path) -> None:
    acc = savings(db)
    first = import_file(client, fx, acc)
    again = import_file(client, fx, acc)  # the same file twice: two imports, one stored file
    other = import_file(client, fx, acc, "hdfc.pdf")
    assert len(stored(isolated)) == 2
    r = client.delete(f"/api/imports/{first['import_id']}/file?confirm=true")
    assert r.json() == {"imports_marked": 2, "file_removed": True}
    by_id = {i["id"]: i for i in client.get("/api/imports").json()}
    assert by_id[first["import_id"]]["file_stored"] is False and by_id[again["import_id"]]["file_stored"] is False
    assert by_id[other["import_id"]]["file_stored"] is True and len(stored(isolated)) == 1


def test_deleting_twice_is_a_410_the_second_time(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    done = import_file(client, fx, savings(db))
    assert client.delete(f"/api/imports/{done['import_id']}/file?confirm=true").status_code == 200
    r = client.delete(f"/api/imports/{done['import_id']}/file?confirm=true")
    assert r.status_code == 410 and error(r)["code"] == "file_not_stored"


def test_deleting_a_file_already_gone_from_disk_still_marks_the_import(client: TestClient, db: sqlite3.Connection,
                                                                       fx: dict[str, bytes], isolated: Path) -> None:
    done = import_file(client, fx, savings(db))
    for f in isolated.iterdir():
        f.unlink()
    r = client.delete(f"/api/imports/{done['import_id']}/file?confirm=true")
    assert r.status_code == 200 and r.json() == {"imports_marked": 1, "file_removed": False}


def test_deleting_an_unknown_import_is_a_404(client: TestClient) -> None:
    r = client.delete("/api/imports/999/file?confirm=true")
    assert r.status_code == 404 and error(r)["code"] == "import_not_found"


def test_deleting_an_old_import_deletes_nothing(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                isolated: Path) -> None:
    acc = savings(db)
    import_file(client, fx, acc)
    old = transactions.insert_import(db, NewImport(acc, "HDFC", "detected", 90, "old.xlsx", "a" * 64, "xlsx"),
                                     [NewTxn("2026-01-05", "debit", 100, 900, "UPI-TEST ONE", None)])
    assert client.delete(f"/api/imports/{old.import_id}/file?confirm=true").status_code == 410
    assert len(stored(isolated)) == 1


# --- GET /api/imports/coverage ---

def stmt(db: sqlite3.Connection, acc: int, seed: str, start: str, end: str, rows: list[NewTxn]) -> int:
    imp = NewImport(acc, "HDFC", "detected", 90, f"{seed}.xlsx", (seed * 64)[:64], "xlsx", period_from=start,
                    period_to=end)
    return transactions.insert_import(db, imp, rows).import_id


def tx(date: str, amount: int, balance: int, note: str = "ONE") -> NewTxn:
    return NewTxn(date, "debit", amount, balance, f"UPI-TEST {note}", None)


def test_coverage_is_empty_without_imports(client: TestClient) -> None:
    r = client.get("/api/imports/coverage")
    assert r.status_code == 200 and r.json() == []


def test_a_missing_month_is_reported_as_a_gap(client: TestClient, db: sqlite3.Connection) -> None:
    acc = savings(db)
    stmt(db, acc, "a", "2026-07-01", "2026-07-31", [tx("2026-07-05", 100, 900)])
    stmt(db, acc, "b", "2026-09-01", "2026-09-30", [tx("2026-09-05", 100, 500)])
    [c] = client.get("/api/imports/coverage").json()
    assert (c["account_id"], c["account_name"], c["bank"], c["imports"]) == (acc, "Test Savings", "HDFC", 2)
    assert [(r["period_from"], r["period_to"]) for r in c["ranges"]] == [("2026-07-01", "2026-07-31"), ("2026-09-01", "2026-09-30")]
    assert c["gaps"] == [{"period_from": "2026-08-01", "period_to": "2026-08-31", "days": 31, "closing_paise": 900,
                          "opening_paise": 600, "balances_match": False}]
    assert c["jumps"] == []


def test_a_quiet_stretch_with_equal_balances_is_not_a_gap(client: TestClient, db: sqlite3.Connection) -> None:
    acc = savings(db)
    stmt(db, acc, "a", "2026-07-01", "2026-07-31", [tx("2026-07-05", 100, 900)])
    stmt(db, acc, "b", "2026-09-01", "2026-09-30", [tx("2026-09-05", 100, 800)])  # opens at 900: nothing moved in August
    [c] = client.get("/api/imports/coverage").json()
    assert c["gaps"] == [] and c["jumps"] == []
    assert [(r["period_from"], r["period_to"]) for r in c["ranges"]] == [("2026-07-01", "2026-09-30")]


def test_a_balance_that_does_not_carry_over_is_reported(client: TestClient, db: sqlite3.Connection) -> None:
    acc = savings(db)
    first = stmt(db, acc, "a", "2026-07-01", "2026-07-31", [tx("2026-07-05", 100, 900)])
    second = stmt(db, acc, "b", "2026-08-01", "2026-08-31", [tx("2026-08-05", 100, 700)])  # opens at 800, not 900
    [c] = client.get("/api/imports/coverage").json()
    assert c["gaps"] == [] and [(r["period_from"], r["period_to"]) for r in c["ranges"]] == [("2026-07-01", "2026-08-31")]
    assert c["jumps"] == [{"previous_import_id": first, "next_import_id": second, "previous_to": "2026-07-31",
                           "next_from": "2026-08-01", "closing_paise": 900, "opening_paise": 800}]


def test_statements_that_follow_on_have_no_jump(client: TestClient, db: sqlite3.Connection) -> None:
    acc = savings(db)
    stmt(db, acc, "a", "2026-07-01", "2026-07-31", [tx("2026-07-05", 100, 900)])
    stmt(db, acc, "b", "2026-08-01", "2026-08-31", [tx("2026-08-05", 100, 800)])
    [c] = client.get("/api/imports/coverage").json()
    assert c["gaps"] == [] and c["jumps"] == []


def test_undone_imports_do_not_cover_anything(client: TestClient, db: sqlite3.Connection) -> None:
    acc = savings(db)
    stmt(db, acc, "a", "2026-07-01", "2026-07-31", [tx("2026-07-05", 100, 900)])
    gone = stmt(db, acc, "b", "2026-08-01", "2026-08-31", [tx("2026-08-05", 100, 800)])
    db.execute('UPDATE "import" SET status = \'undone\', undone_at = \'2026-10-22T00:00:00+00:00\' WHERE id = ?', (gone,))
    [c] = client.get("/api/imports/coverage").json()
    assert (c["imports"], [(r["period_from"], r["period_to"]) for r in c["ranges"]]) == (1, [("2026-07-01", "2026-07-31")])


def test_accounts_are_covered_separately(client: TestClient, db: sqlite3.Connection) -> None:
    a, b = savings(db), savings(db, "XXXXXXXXXX0002", "Test Savings Two")
    stmt(db, a, "a", "2026-07-01", "2026-07-31", [tx("2026-07-05", 100, 900)])
    stmt(db, b, "b", "2026-09-01", "2026-09-30", [tx("2026-09-05", 100, 900, "TWO")])
    got = {c["account_id"]: c for c in client.get("/api/imports/coverage").json()}
    assert set(got) == {a, b} and got[a]["gaps"] == [] and got[b]["gaps"] == []


def test_a_committed_statement_is_covered_for_its_printed_period(client: TestClient, db: sqlite3.Connection,
                                                                 fx: dict[str, bytes]) -> None:
    acc = savings(db)
    import_file(client, fx, acc)
    import_file(client, fx, acc, "hdfc.pdf")
    [c] = client.get("/api/imports/coverage").json()
    assert [(r["period_from"], r["period_to"]) for r in c["ranges"]] == [("2026-07-01", "2026-09-30")]
    assert c["gaps"] == [] and c["jumps"] == [] and c["imports"] == 2


# --- the session ---

def test_the_history_routes_need_a_session(anon: TestClient) -> None:
    assert anon.get("/api/imports").status_code == 401
    assert anon.get("/api/imports/coverage").status_code == 401
    assert anon.get("/api/imports/1/file").status_code == 401
    assert anon.delete("/api/imports/1/file?confirm=true").status_code == 401
