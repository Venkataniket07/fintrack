"""Migration 007's data move: a person the user chose becomes the person field and the payee is found again.
All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app.repo import moves
from app.repo.db import MIGRATIONS, connect
from tests.repo.conftest import NOW, add_account, add_party, add_txn, insert

BEFORE_007 = ("002_transaction_note_and_person.sql", "003_query_indexes.sql", "004_review_label.sql",
              "005_app_setting.sql", "006_recovery_code.sql")
PAT = "UPI-TEST PAT ONE-PAT.ONE@OKTEST-TEST0000001-612345678901-RENT"
SAM = "UPI-TEST SAM TWO-SAM.TWO@OKTEST-TEST0000001-612345678902-LUNCH"
SHOP = "UPI-TEST SHOP THREE-SHOP3@OKTEST-TEST0000001-612345678903-BILL"


@pytest.fixture
def v6(tmp_path: Path) -> tuple[str, sqlite3.Connection]:
    """A database as the app left it before a person was its own field."""
    folder = tmp_path / "migrations"
    folder.mkdir()
    for name in BEFORE_007:
        (folder / name).write_text((MIGRATIONS / name).read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v6.db")
    conn = connect(path, migrations_dir=folder)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 6
    return path, conn


def alias(conn: sqlite3.Connection, party: int, value: str, kind: str = "vpa") -> None:
    conn.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, ?, ?, 'auto')", (party, kind, value))


def row(conn: sqlite3.Connection, account: int, narration: str, party: int | None, source: str | None,
        date: str = "2026-01-05", amount: int = 50_000) -> int:
    tid = add_txn(conn, account, "debit", amount, date, narration=narration)
    conn.execute('UPDATE "transaction" SET party_id = ?, party_source = ? WHERE id = ?', (party, source, tid))
    return tid


def state(conn: sqlite3.Connection, tid: int) -> tuple[object, ...]:
    return tuple(conn.execute('SELECT party_id, party_source, person_id, person_source FROM "transaction" WHERE id = ?',
                              (tid,)).fetchone())


def series(conn: sqlite3.Connection, account: int, party: int, members: list[int], status: str = "confirmed",
           amount: int = 50_000) -> int:
    sid = insert(conn, "INSERT INTO recurring_series (account_id, party_id, direction, cadence, expected_amount_paise,"
                 " status, created_at, decided_at) VALUES (?, ?, 'debit', 'monthly', ?, ?, ?, ?)",
                 (account, party, amount, status, NOW, None if status == "suggested" else NOW))
    for tid in members:
        conn.execute("INSERT INTO recurring_series_txn (transaction_id, series_id, account_id, direction)"
                     " VALUES (?, ?, ?, 'debit')", (tid, sid, account))
    return sid


def test_three_hand_set_persons_become_three_person_ids_and_their_payees_are_found_again(
        v6: tuple[str, sqlite3.Connection]) -> None:
    path, conn = v6
    account = add_account(conn)
    pat_payee, sam_payee = add_party(conn, "Test Payee Pat"), add_party(conn, "Test Payee Sam")
    pat, sam = add_party(conn, "Test Pat", "person"), add_party(conn, "Test Sam", "person")
    alias(conn, pat_payee, "pat.one@oktest")
    alias(conn, sam_payee, "sam.two@oktest")
    a = row(conn, account, PAT, pat, "manual", "2026-01-05")
    b = row(conn, account, PAT, pat, "manual", "2026-02-05")
    c = row(conn, account, SAM, sam, "manual", "2026-02-06")
    untouched = row(conn, account, SAM, sam_payee, "auto", "2026-03-06")
    conn.close()

    conn = connect(path)
    assert state(conn, a) == (pat_payee, "auto", pat, "manual")
    assert state(conn, b) == (pat_payee, "auto", pat, "manual")
    assert state(conn, c) == (sam_payee, "auto", sam, "manual")
    assert state(conn, untouched) == (sam_payee, "auto", None, None)
    assert conn.execute('SELECT count(*) FROM "transaction" WHERE person_id IS NOT NULL').fetchone()[0] == 3
    conn.close()


def test_a_choice_of_nobody_stays_a_manual_empty_person_and_the_payee_is_found(
        v6: tuple[str, sqlite3.Connection]) -> None:
    path, conn = v6
    account = add_account(conn)
    payee = add_party(conn, "Test Payee Pat")
    alias(conn, payee, "pat.one@oktest")
    tid = row(conn, account, PAT, None, "manual")
    conn.close()

    conn = connect(path)
    assert state(conn, tid) == (payee, "auto", None, "manual")
    conn.close()


def test_a_payee_that_cannot_be_found_is_left_for_the_resolver(v6: tuple[str, sqlite3.Connection]) -> None:
    path, conn = v6
    account = add_account(conn)
    pat = add_party(conn, "Test Pat", "person")
    tid = row(conn, account, PAT, pat, "manual")
    conn.close()

    conn = connect(path)
    assert state(conn, tid) == (None, None, pat, "manual")  # party_source NULL: the next resolver pass fills it
    conn.close()


def test_a_payee_merged_into_a_person_before_is_a_confirmed_link_and_keeps_its_party(
        v6: tuple[str, sqlite3.Connection]) -> None:
    path, conn = v6
    account = add_account(conn)
    pat = add_party(conn, "Test Pat", "person")
    alias(conn, pat, "pat.one@oktest")  # what a merge does: the aliases go to the person
    tid = row(conn, account, PAT, pat, "auto")
    conn.close()

    conn = connect(path)
    assert state(conn, tid) == (pat, "auto", pat, "link")
    conn.close()


def test_a_series_held_under_a_person_follows_its_rows_to_the_payee(v6: tuple[str, sqlite3.Connection]) -> None:
    path, conn = v6
    account = add_account(conn)
    payee, pat = add_party(conn, "Test Payee Pat"), add_party(conn, "Test Pat", "person")
    alias(conn, payee, "pat.one@oktest")
    members = [row(conn, account, PAT, pat, "manual", f"2026-0{m}-05") for m in (1, 2, 3)]
    sid = series(conn, account, pat, members)
    before = conn.execute("SELECT count(*) FROM recurring_series").fetchone()[0]
    conn.close()

    conn = connect(path)
    assert conn.execute("SELECT count(*) FROM recurring_series").fetchone()[0] == before
    assert conn.execute("SELECT party_id, status FROM recurring_series WHERE id = ?", (sid,)).fetchone() == (payee, "confirmed")
    assert [r[0] for r in conn.execute("SELECT transaction_id FROM recurring_series_txn ORDER BY 1")] == members
    conn.close()


def test_a_series_that_would_clash_with_the_payees_own_or_spans_payees_is_left_where_it_is(
        v6: tuple[str, sqlite3.Connection]) -> None:
    path, conn = v6
    account = add_account(conn)
    payee, other = add_party(conn, "Test Payee Pat"), add_party(conn, "Test Payee Sam")
    pat = add_party(conn, "Test Pat", "person")
    alias(conn, payee, "pat.one@oktest")
    alias(conn, other, "sam.two@oktest")
    clash = [row(conn, account, PAT, pat, "manual", f"2026-0{m}-05") for m in (1, 2)]
    series(conn, account, payee, [], "suggested")  # the payee already has a series of this kind
    held = series(conn, account, pat, clash)
    spans = [row(conn, account, PAT, pat, "manual", "2026-04-05", 70_000),
             row(conn, account, SAM, pat, "manual", "2026-05-05", 70_000)]
    spanning = series(conn, account, pat, spans, amount=70_000)
    conn.close()

    conn = connect(path)
    assert conn.execute("SELECT party_id FROM recurring_series WHERE id = ?", (held,)).fetchone()[0] == pat
    assert conn.execute("SELECT party_id FROM recurring_series WHERE id = ?", (spanning,)).fetchone()[0] == pat
    conn.close()


def test_a_series_under_a_shop_is_not_touched(v6: tuple[str, sqlite3.Connection]) -> None:
    path, conn = v6
    account = add_account(conn)
    shop = add_party(conn, "Test Shop")
    alias(conn, shop, "shop3@oktest")
    members = [row(conn, account, SHOP, shop, "auto", f"2026-0{m}-05") for m in (1, 2, 3)]
    sid = series(conn, account, shop, members)
    conn.close()

    conn = connect(path)
    assert conn.execute("SELECT party_id FROM recurring_series WHERE id = ?", (sid,)).fetchone()[0] == shop
    assert all(state(conn, t) == (shop, "auto", None, None) for t in members)
    conn.close()


def test_a_failing_move_leaves_the_database_at_version_6(v6: tuple[str, sqlite3.Connection],
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    path, conn = v6
    account = add_account(conn)
    pat = add_party(conn, "Test Pat", "person")
    tid = row(conn, account, PAT, pat, "manual")
    conn.close()

    def boom(_: sqlite3.Connection) -> None:
        raise RuntimeError("test failure")

    with monkeypatch.context() as patch:
        patch.setitem(moves.AFTER, 7, boom)
        with pytest.raises(RuntimeError, match="test failure"):
            connect(path)
    raw = sqlite3.connect(path)
    assert raw.execute("PRAGMA user_version").fetchone()[0] == 6
    assert "person_id" not in {r[1] for r in raw.execute('PRAGMA table_info("transaction")')}
    assert raw.execute('SELECT party_id, party_source FROM "transaction" WHERE id = ?', (tid,)).fetchone() == (pat, "manual")
    raw.close()
    for old in (Path(path).parent / "backups").glob("*.db"):
        old.unlink()  # a copy is named to the second, and the retry comes at once

    conn = connect(path)  # the next start does the whole move
    assert state(conn, tid)[2:] == (pat, "manual")
    conn.close()


def test_reopening_a_moved_database_changes_nothing(v6: tuple[str, sqlite3.Connection]) -> None:
    path, conn = v6
    account = add_account(conn)
    payee, pat = add_party(conn, "Test Payee Pat"), add_party(conn, "Test Pat", "person")
    alias(conn, payee, "pat.one@oktest")
    tid = row(conn, account, PAT, pat, "manual")
    conn.close()
    conn = connect(path)
    first = state(conn, tid)
    conn.close()
    conn = connect(path)
    assert state(conn, tid) == first
    conn.close()
