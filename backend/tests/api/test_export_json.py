"""The JSON export and its load into an empty database. All data is invented."""

import json
import re
import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config, storage
from app.repo import accounts, backup as repo, parties, rules, transactions, transfers
from app.repo.db import connect
from app.repo.transactions import NewImport, NewTxn
from app.repo.transfers import NewLink
from app.rules.ruleset import RuleSet
from app.services import backup as service
from tests.repo.conftest import NOW, add_txn, count, insert

SECRET = "test-pass-phrase-1"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(config, "STAGING_DIR", scratch)  # a download must leave nothing here


@pytest.fixture
def target(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """A new, empty database to load into."""
    conn = connect(str(tmp_path / "target.db"))
    yield conn
    conn.close()


def populate(db: sqlite3.Connection) -> None:
    """Two accounts, a party with an alias, imports, rows with a note and a person, one link of each status,
    a confirmed series with an occurrence, a snapshot, and an id gap in the transactions."""
    me = parties.get_self_party(db).id
    a = accounts.create_account(db, me, "savings", "Test Savings", "HDFC").id
    b = accounts.create_account(db, me, "current", "Test Current", "HDFC").id
    shop = parties.create_party(db, "merchant", "Test Shop")
    parties.add_alias(db, shop.id, "vpa", "testshop@bank", "manual")
    storage.put(b"kept statement")
    transactions.insert_import(db, NewImport(a, "hdfc", "detected", 90, "a.xlsx", "a" * 64, "xlsx"), [
        NewTxn("2026-01-05", "debit", 1_000, 9_000, "OUT ONE", None),
        NewTxn("2026-01-06", "debit", 2_000, 7_000, "OUT TWO", None),
        NewTxn("2026-01-07", "debit", 3_000, 4_000, "OUT THREE", None),
        NewTxn("2026-01-10", "debit", 500, 3_500, "UPI-TEST SHOP", "R1", flags=("balance-break",), channel="UPI",
               category_key="groceries", category_source="rule")])
    transactions.insert_import(db, NewImport(b, "hdfc", "detected", 90, "b.xlsx", "b" * 64, "xlsx"), [
        NewTxn("2026-01-05", "credit", 1_000, 1_000, "IN ONE", None),
        NewTxn("2026-01-06", "credit", 2_000, 3_000, "IN TWO", None)])
    ids = {n: i for i, n in db.execute('SELECT id, narration FROM "transaction"')}
    transactions.set_auto_party(db, ids["UPI-TEST SHOP"], shop.id)
    transactions.set_note(db, ids["UPI-TEST SHOP"], "weekly shop")
    transfers.insert_links(db, [NewLink(1_000, a, ids["OUT ONE"], b, ids["IN ONE"], "confirmed", "manual", None),
                                NewLink(2_000, a, ids["OUT TWO"], b, ids["IN TWO"], "rejected", "matcher", 60),
                                NewLink(3_000, a, ids["OUT THREE"], b, None, "suggested", "matcher", 70)])
    sid = insert(db, "INSERT INTO recurring_series (account_id, party_id, direction, cadence, due_day,"
                     " expected_amount_paise, status, created_at, decided_at)"
                     " VALUES (?, ?, 'debit', 'monthly', 10, 500, 'confirmed', ?, ?)", (a, shop.id, NOW, NOW))
    db.execute("INSERT INTO recurring_series_txn (transaction_id, series_id, account_id, direction)"
               " VALUES (?, ?, ?, 'debit')", (ids["UPI-TEST SHOP"], sid, a))
    accounts.add_snapshot(db, a, "2026-01-31", 3_500, "manual")
    gone = add_txn(db, b, narration="REMOVED", date="2026-01-20", amount=700, balance=None)
    db.execute('DELETE FROM "transaction" WHERE id = ?', (gone,))
    seed = RuleSet.model_validate({
        "categories": [{"key": "groceries", "label": "Groceries", "kind": "expense"},
                       {"key": "refund", "label": "Refund", "kind": "income"}],
        "rules": [{"ref": "groceries", "priority": 10, "category": "groceries", "refund_eligible": True,
                   "when": {"op": "contains_word", "field": "subject", "value": "shop"}}],
        "refund_category": "refund"})
    draft = rules.create_draft(db, seed, source="seed", source_sha256="c" * 64)
    rules.activate(db, draft.id)
    run = rules.create_run(db, "apply", draft.id, from_ruleset_id=draft.id)
    rules.transition(db, run, "running")
    rules.record_chunk(db, run, [rules.Change(ids["UPI-TEST SHOP"], None, "none", "groceries", "rule",
                                              rules.rule_ids(db, draft.id)["groceries"], "rule")],
                       cursor_txn_id=ids["UPI-TEST SHOP"], seen=1)
    rules.transition(db, run, "completed")


def everything(conn: sqlite3.Connection) -> dict[str, list[tuple[Any, ...]]]:
    return {t: list(repo.dump_table(conn, t)) for t in repo.EXPORT_TABLES}


def export(db: sqlite3.Connection, tmp_path: Path, name: str = "export.json") -> Path:
    path = tmp_path / name
    service.write_json(db, path)
    return path


def tamper(path: Path, change: Callable[[dict[str, Any]], None]) -> Path:
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    out = path.with_name("tampered.json")
    out.write_text(json.dumps(data), encoding="utf-8")
    return out


def untouched(conn: sqlite3.Connection) -> bool:
    """Still a new database: no data, and the one self party it started with."""
    return repo.is_blank(conn) and count(conn, "party") == 1


def test_every_table_is_either_exported_or_left_out_on_purpose(db: sqlite3.Connection) -> None:
    """A migration that adds a table fails here until it is added to one list or the other."""
    assert set(repo.table_names(db)) == set(repo.EXPORT_TABLES) | set(repo.NOT_EXPORTED)


def test_the_export_holds_every_table_whole_with_its_ids(db: sqlite3.Connection, tmp_path: Path) -> None:
    populate(db)
    summary = service.write_json(db, tmp_path / "export.json")
    data = json.loads((tmp_path / "export.json").read_text(encoding="utf-8"))

    assert data["format"] == "fintrack-export" and data["format_version"] == 1
    assert data["schema_version"] == repo.schema_version(db)
    assert list(data["tables"]) == list(repo.EXPORT_TABLES)
    for table in repo.EXPORT_TABLES:
        assert len(data["tables"][table]["rows"]) == count(db, table) == summary.tables[table]
        assert data["tables"][table]["columns"] == repo.table_columns(db, table)
    txn = data["tables"]["transaction"]
    assert {"note", "party_source"} <= set(txn["columns"])  # the migration's columns travel too
    assert [r[0] for r in txn["rows"]] == [r[0] for r in db.execute('SELECT id FROM "transaction" ORDER BY id')]
    amount = txn["columns"].index("amount_paise")
    assert all(type(r[amount]) is int for r in txn["rows"])  # paise stay integers


def test_the_export_leaves_out_the_password_hash_and_the_logins(client: TestClient, db: sqlite3.Connection,
                                                                tmp_path: Path) -> None:
    populate(db)
    assert count(db, "app_auth") == 1 and count(db, "session") == 1
    text = export(db, tmp_path).read_text(encoding="utf-8")
    hashes = [db.execute("SELECT scrypt_hash FROM app_auth").fetchone()[0], db.execute("SELECT salt FROM app_auth").fetchone()[0],
              db.execute("SELECT token_hash FROM session").fetchone()[0]]
    assert all(h not in text for h in hashes) and "app_auth" not in text and SECRET not in text


def test_an_empty_database_exports_empty_tables(db: sqlite3.Connection, tmp_path: Path) -> None:
    summary = service.write_json(db, tmp_path / "export.json")
    assert summary.tables["party"] == 1 and summary.rows == 1


def test_an_export_never_overwrites_a_file_and_a_failure_leaves_none(db: sqlite3.Connection, tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    keep = tmp_path / "keep.json"
    keep.write_text("keep me")
    with pytest.raises(FileExistsError):
        service.write_json(db, keep)
    assert keep.read_text() == "keep me"

    def boom(*_: object) -> None:
        raise OSError("disk full")

    populate(db)
    monkeypatch.setattr(repo, "dump_table", boom)
    with pytest.raises(OSError):
        service.write_json(db, tmp_path / "partial.json")
    assert not (tmp_path / "partial.json").exists()


def test_a_round_trip_gives_identical_rows_and_links(db: sqlite3.Connection, target: sqlite3.Connection,
                                                     tmp_path: Path) -> None:
    populate(db)
    path = export(db, tmp_path)

    summary = service.load_json(target, path)

    assert everything(target) == everything(db)  # same ids, same values, same links
    assert summary.tables == {t: count(db, t) for t in repo.EXPORT_TABLES}
    assert list(repo.export_rows(target)) == list(repo.export_rows(db))
    assert target.execute("PRAGMA foreign_key_check").fetchall() == []
    again = export(target, tmp_path, "again.json")  # the loaded copy exports the same file
    first, second = (json.loads(p.read_text(encoding="utf-8")) for p in (path, again))
    for doc in (first, second):
        doc.pop("created_at")
    assert first == second


def test_ids_keep_their_gaps_and_new_rows_continue_after_them(db: sqlite3.Connection, target: sqlite3.Connection,
                                                              tmp_path: Path) -> None:
    populate(db)
    top = db.execute('SELECT max(id) FROM "transaction"').fetchone()[0]
    assert db.execute('SELECT count(*) FROM "transaction"').fetchone()[0] < top + 1  # the removed row left a gap
    service.load_json(target, export(db, tmp_path))
    assert [r[0] for r in target.execute('SELECT id FROM "transaction" ORDER BY id')] == \
           [r[0] for r in db.execute('SELECT id FROM "transaction" ORDER BY id')]
    assert add_txn(target, 1, date="2026-02-01", narration="LATER", dedupe="f" * 40) == top + 1


def test_the_self_party_of_the_export_replaces_the_new_databases(db: sqlite3.Connection, target: sqlite3.Connection,
                                                                 tmp_path: Path) -> None:
    db.execute("INSERT INTO party (id, kind, name) VALUES (7, 'person', 'Test Person')")
    db.execute("UPDATE party SET id = 3, name = 'Test Owner' WHERE kind = 'self'")
    service.load_json(target, export(db, tmp_path))
    assert target.execute("SELECT id, kind, name FROM party ORDER BY id").fetchall() == \
           [(3, "self", "Test Owner"), (7, "person", "Test Person")]


def test_a_row_may_point_at_a_row_that_comes_later(db: sqlite3.Connection, target: sqlite3.Connection,
                                                   tmp_path: Path) -> None:
    me = parties.get_self_party(db).id
    first = accounts.create_account(db, me, "savings", "Test Savings", "HDFC").id
    second = accounts.create_account(db, me, "deposit", "Test Deposit", "SBI").id
    db.execute("UPDATE account SET parent_account_id = ? WHERE id = ?", (second, first))
    service.load_json(target, export(db, tmp_path))
    assert everything(target) == everything(db)


def test_a_database_that_holds_data_is_refused_and_left_as_it_was(db: sqlite3.Connection, target: sqlite3.Connection,
                                                                  tmp_path: Path) -> None:
    populate(db)
    path = export(db, tmp_path)
    accounts.create_account(target, parties.get_self_party(target).id, "savings", "Test Other", "HDFC")
    before = everything(target)
    with pytest.raises(service.ExportError, match="already holds data"):
        service.load_json(target, path)
    assert everything(target) == before

    other = connect(str(tmp_path / "other.db"))
    other.execute("INSERT INTO party (kind, name) VALUES ('person', 'Test Person')")  # a party alone is data too
    with pytest.raises(service.ExportError, match="already holds data"):
        service.load_json(other, path)
    other.close()


def test_a_second_load_is_refused(db: sqlite3.Connection, target: sqlite3.Connection, tmp_path: Path) -> None:
    populate(db)
    path = export(db, tmp_path)
    service.load_json(target, path)
    with pytest.raises(service.ExportError, match="already holds data"):
        service.load_json(target, path)
    assert everything(target) == everything(db)


@pytest.mark.parametrize(("what", "change", "message"), [
    ("another schema", lambda d: d.update(schema_version=d["schema_version"] + 1), "schema"),
    ("another format", lambda d: d.update(format="other"), "not a FinTrack export"),
    ("a newer format version", lambda d: d.update(format_version=2), "format 2"),
    ("no schema version", lambda d: d.pop("schema_version"), "which schema"),
    ("a missing table", lambda d: d["tables"].pop("transfer_link"), "tables this app expects"),
    ("an extra table", lambda d: d["tables"].update(session={"columns": [], "rows": []}), "tables this app expects"),
    ("a malformed table", lambda d: d["tables"].update(account={"columns": "id"}), "malformed"),
    ("other columns", lambda d: d["tables"]["account"]["columns"].reverse(), "columns are not this database's"),
    ("a short row", lambda d: d["tables"]["account"]["rows"][0].pop(), "integers, text or nulls"),
    ("a row that is not a list", lambda d: d["tables"]["account"]["rows"].append({"id": 9}), "integers, text or nulls"),
    ("a fractional amount", lambda d: d["tables"]["transaction"]["rows"][0].__setitem__(
        d["tables"]["transaction"]["columns"].index("amount_paise"), 12.5), "integers, text or nulls"),
    ("a value the schema refuses", lambda d: d["tables"]["transaction"]["rows"][0].__setitem__(
        d["tables"]["transaction"]["columns"].index("amount_paise"), 0), "transaction: a row was refused"),
    ("a number too big for the database", lambda d: d["tables"]["transaction"]["rows"][0].__setitem__(
        d["tables"]["transaction"]["columns"].index("amount_paise"), 10 ** 30), "transaction: a row was refused"),
    ("a row that points nowhere", lambda d: d["tables"]["party_alias"]["rows"].__setitem__(
        0, [d["tables"]["party_alias"]["rows"][0][0], 999, *d["tables"]["party_alias"]["rows"][0][2:]]), "missing row"),
    ("no self party", lambda d: d["tables"].update(
        party={"columns": d["tables"]["party"]["columns"], "rows": []}), "refused|missing row|exactly one"),
])
def test_a_bad_export_is_refused_and_nothing_is_loaded(db: sqlite3.Connection, target: sqlite3.Connection,
                                                       tmp_path: Path, what: str, change: Callable[[dict[str, Any]], None],
                                                       message: str) -> None:
    populate(db)
    with pytest.raises(service.ExportError, match=message):
        service.load_json(target, tamper(export(db, tmp_path), change))
    assert untouched(target), what  # all or nothing: the rows loaded before the problem are gone too


@pytest.mark.parametrize("content", ["", "not json", "[1, 2]", "{}", '{"format": "fintrack-export"'])
def test_a_file_that_is_not_an_export_is_refused(target: sqlite3.Connection, tmp_path: Path, content: str) -> None:
    path = tmp_path / "bad.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(service.ExportError):
        service.load_json(target, path)
    assert untouched(target)


def test_a_file_that_cannot_be_read_is_refused(target: sqlite3.Connection, tmp_path: Path) -> None:
    path = tmp_path / "binary.json"
    path.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(service.ExportError):
        service.load_json(target, path)
    with pytest.raises(service.ExportError):
        service.load_json(target, tmp_path / "missing.json")


def test_the_download_needs_a_session(anon: TestClient) -> None:
    assert anon.get("/api/backup/export.json").status_code == 401


def test_the_export_downloads_as_an_attachment_and_loads(client: TestClient, db: sqlite3.Connection,
                                                         target: sqlite3.Connection, tmp_path: Path) -> None:
    populate(db)
    r = client.get("/api/backup/export.json")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert re.fullmatch(r'attachment; filename="fintrack-export-\d{4}-\d{2}-\d{2}\.json"', r.headers["content-disposition"])
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    assert list((tmp_path / "scratch").iterdir()) == []
    saved = tmp_path / "downloaded.json"
    saved.write_bytes(r.content)
    service.load_json(target, saved)
    assert everything(target) == everything(db)


def test_a_failed_download_leaves_no_temporary_file(client: TestClient, tmp_path: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(service, "write_json", boom)
    with pytest.raises(OSError):
        client.get("/api/backup/export.json")
    assert list((tmp_path / "scratch").iterdir()) == []
