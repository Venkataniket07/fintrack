"""app.tools.measure: counts from a copy of the database, read-only. All data is invented."""

import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from app import entities
from app.categorize import parse_categories
from app.repo.db import connect, latest_version, open_read_only
from app.services import recurring as recurring_service
from app.tools import measure
from tests.repo.conftest import NOW, add_account, add_import, add_link, add_party, add_txn, insert, self_id

SECRET = "TEST SECRET NARRATION"


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A database with two accounts and three rows, one narration that must never be printed."""
    path = tmp_path / "copy.db"
    conn = connect(str(path))
    first = add_account(conn, name="Test Savings Secret")
    second = add_account(conn, name="Test Current Two")
    add_txn(conn, first, narration=SECRET)
    add_txn(conn, first, date="2026-01-06", narration="UPI-TEST MERCHANT ONE")
    add_txn(conn, second, narration="ATM WDL TEST BRANCH 000321")
    conn.close()
    return path


def test_a_write_through_the_read_only_connection_fails(copy: Path) -> None:
    conn = open_read_only(str(copy))
    try:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM \"transaction\"")
        assert conn.execute('SELECT count(*) FROM "transaction"').fetchone()[0] == 3
    finally:
        conn.close()


def test_a_database_the_app_would_migrate_is_refused_and_left_alone(tmp_path: Path) -> None:
    old = tmp_path / "old.db"
    conn = sqlite3.connect(old)
    conn.execute("CREATE TABLE t (x)")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()
    before = old.read_bytes()
    with pytest.raises(RuntimeError, match=f"schema 1.*{latest_version()}"):
        open_read_only(str(old))
    assert old.read_bytes() == before


def test_the_report_holds_counts_only(copy: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert measure.main(["transfers", "--db", str(copy), "--out", str(out)]) == 0
    shown = capsys.readouterr().out
    saved = (out / f"measure-{date.today().isoformat()}.json").read_text(encoding="utf-8")
    for text in (shown, saved):
        assert SECRET not in text and "Secret" not in text and "MERCHANT" not in text
    report = json.loads(saved)
    assert report["database"] == {"accounts": 2, "transactions": 3}
    assert "accounts: 2" in shown and "transactions: 3" in shown


def test_the_database_is_not_changed(copy: Path, tmp_path: Path) -> None:
    before = copy.read_bytes()
    measure.main(["transfers", "--db", str(copy), "--out", str(tmp_path / "out")])
    assert copy.read_bytes() == before


def test_a_second_report_on_the_same_day_adds_to_the_file(copy: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    target = out / f"measure-{date.today().isoformat()}.json"
    out.mkdir()
    target.write_text(json.dumps({"database": {"accounts": 0, "transactions": 0}, "recurring": {"suggested": 4}}))
    measure.main(["transfers", "--db", str(copy), "--out", str(out)])
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["recurring"] == {"suggested": 4} and "transfers" in saved and saved["database"]["accounts"] == 2


def test_a_value_that_is_not_a_count_is_refused(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="counts only"):
        measure.save({"transfers": {"payee": "Test Name"}}, tmp_path)  # type: ignore[dict-item]


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert measure.main(["transfers", "--db", str(missing), "--out", str(tmp_path / "out")]) == 1
    assert "No database" in capsys.readouterr().out and not missing.exists() and not (tmp_path / "out").exists()


def test_the_database_must_be_named(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        measure.main(["transfers"])
    assert "--db" in capsys.readouterr().err


def add_pair(conn: sqlite3.Connection, a: int, b: int, amount: int, status: str, source: str = "matcher") -> None:
    """A debit in `a` and the matching credit in `b`, linked."""
    out = add_txn(conn, a, "debit", amount, narration=f"OUT {amount}")
    into = add_txn(conn, b, "credit", amount, narration=f"IN {amount}")
    link = add_link(conn, a, b, amount, out, into, status)
    conn.execute("UPDATE transfer_link SET source = ? WHERE id = ?", (source, link))


@pytest.fixture
def linked(tmp_path: Path) -> Path:
    """Matcher: 1 suggested, 3 confirmed, 1 rejected. By hand: 2 confirmed and 1 rejected."""
    path = tmp_path / "linked.db"
    conn = connect(str(path))
    a, b = add_account(conn), add_account(conn, name="Test Current Two")
    for amount, status, source in [(1_000, "suggested", "matcher"), (2_000, "confirmed", "matcher"),
                                   (3_000, "confirmed", "matcher"), (4_000, "confirmed", "matcher"),
                                   (5_000, "rejected", "matcher"), (6_000, "confirmed", "manual"),
                                   (7_000, "confirmed", "manual"), (8_000, "rejected", "manual")]:
        add_pair(conn, a, b, amount, status, source)
    conn.close()
    return path


def test_transfers_counts_what_the_matcher_suggested_and_you_decided(linked: Path) -> None:
    conn = open_read_only(str(linked))
    try:
        got = measure.transfers(conn)
        assert got.items() >= {"suggested": 1, "confirmed": 3, "rejected": 1, "share_right_pct": 75.0,
                               "manual_links": 2}.items()
    finally:
        conn.close()


def test_the_share_right_is_left_out_until_something_is_decided(copy: Path) -> None:
    conn = open_read_only(str(copy))
    try:
        got = measure.transfers(conn)
        assert got.items() >= {"suggested": 0, "confirmed": 0, "rejected": 0, "manual_links": 0}.items()
        assert "share_right_pct" not in got
    finally:
        conn.close()


def test_the_transfer_counts_are_printed_and_saved(linked: Path, tmp_path: Path,
                                                   capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert measure.main(["transfers", "--db", str(linked), "--out", str(out)]) == 0
    shown = capsys.readouterr().out
    assert "confirmed: 3" in shown and "share_right_pct: 75.0" in shown and "manual_links: 2" in shown
    saved = json.loads((out / f"measure-{date.today().isoformat()}.json").read_text(encoding="utf-8"))
    assert saved["transfers"]["rejected"] == 1


def test_the_share_found_is_matcher_links_over_those_plus_every_miss(linked: Path) -> None:
    conn = open_read_only(str(linked))
    try:
        got = measure.transfers(conn)
    finally:
        conn.close()
    assert got["missed_transfers"] == 2 and got["yes_answers"] == 0 and got["found_share_pct"] == 60.0


def add_answer(conn: sqlite3.Connection, debit: int, credit: int, answer: str) -> None:
    conn.execute("INSERT INTO review_label (kind, debit_txn_id, credit_txn_id, answer, created_at)"
                 " VALUES ('missed_transfer', ?, ?, ?, ?)", (debit, credit, answer, NOW))


@pytest.fixture
def answered(tmp_path: Path) -> Path:
    """Matcher: 3 confirmed. By hand: 2 confirmed. Yes answers: 2 that made a manual link, 1 whose link is gone.
    One no answer."""
    path = tmp_path / "answered.db"
    conn = connect(str(path))
    a, b = add_account(conn), add_account(conn, name="Test Current Two")
    for amount, source in [(1_000, "matcher"), (2_000, "matcher"), (3_000, "matcher"), (4_000, "manual"),
                           (5_000, "manual")]:
        add_pair(conn, a, b, amount, "confirmed", source)
    for amount, answer, link in [(6_000, "yes", "manual"), (7_000, "yes", "manual"), (8_000, "yes", None),
                                 (9_000, "no", None)]:
        out = add_txn(conn, a, "debit", amount, narration=f"OUT {amount}")
        into = add_txn(conn, b, "credit", amount, narration=f"IN {amount}")
        if link:
            conn.execute("UPDATE transfer_link SET source = ? WHERE id = ?",
                         (link, add_link(conn, a, b, amount, out, into, "confirmed")))
        add_answer(conn, out, into, answer)
    conn.close()
    return path


def test_a_yes_answer_counts_as_a_miss_once_whether_or_not_its_link_is_still_there(answered: Path) -> None:
    conn = open_read_only(str(answered))
    try:
        got = measure.transfers(conn)
    finally:
        conn.close()
    assert got["yes_answers"] == 3 and got["manual_links"] == 4
    assert got["missed_transfers"] == 5 and got["found_share_pct"] == 37.5


def test_the_share_found_is_left_out_until_there_is_something_to_compare(copy: Path) -> None:
    conn = open_read_only(str(copy))
    try:
        got = measure.transfers(conn)
    finally:
        conn.close()
    assert got["missed_transfers"] == 0 and "found_share_pct" not in got


def test_the_share_found_is_printed_and_saved(answered: Path, tmp_path: Path,
                                              capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert measure.main(["transfers", "--db", str(answered), "--out", str(out)]) == 0
    assert "found_share_pct: 37.5" in capsys.readouterr().out
    saved = json.loads((out / f"measure-{date.today().isoformat()}.json").read_text(encoding="utf-8"))
    assert saved["transfers"]["missed_transfers"] == 5


STRANGER = "IMPS-400000000002-SOMEONE ELSE-TESTBANK-XXXXXXXX0003-TRANSFER"
OWN_NAME = "IMPS-400000000001-TEST OWNER NAME-TESTBANK-XXXXXXXX0002-TRANSFER"


def add_row(conn: sqlite3.Connection, account: int, direction: str, amount: int, date: str, narration: str,
            ref: str | None) -> int:
    row = add_txn(conn, account, direction, amount, date, narration=narration)
    conn.execute('UPDATE "transaction" SET ref_no = ? WHERE id = ?', (ref, row))
    return row


def add_rows(conn: sqlite3.Connection, a: int, b: int, amount: int, narration: str = STRANGER, ref: str | None = None,
             days_apart: int = 0) -> tuple[int, int]:
    """A debit in `a` and a credit of the same amount in `b`, `days_apart` later, both with `ref`."""
    out = add_row(conn, a, "debit", amount, "2026-03-10", narration, ref)
    into = add_row(conn, b, "credit", amount, f"2026-03-{10 + days_apart}", narration, ref)
    return out, into


@pytest.fixture
def near(tmp_path: Path) -> Path:
    """Two near misses (one with a shared reference), one pair that has evidence, a confirmed pair with a
    shared reference, a confirmed pair without one, and a rejected pair."""
    path = tmp_path / "near.db"
    conn = connect(str(path))
    a, b = add_account(conn), add_account(conn, name="Test Current Two")
    conn.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, 'name', 'test owner name', 'manual')",
                 (self_id(conn),))
    add_rows(conn, a, b, 1_000, ref="REF001")
    add_rows(conn, a, b, 2_000, days_apart=2)
    add_rows(conn, a, b, 3_000, narration=OWN_NAME)
    out, into = add_rows(conn, a, b, 4_000, ref="REF004")
    add_link(conn, a, b, 4_000, out, into, "confirmed")
    out, into = add_rows(conn, a, b, 5_000)
    add_link(conn, a, b, 5_000, out, into, "confirmed")
    out, into = add_rows(conn, a, b, 6_000)
    add_link(conn, a, b, 6_000, out, into, "rejected")
    conn.close()
    return path


def test_near_misses_are_counted_and_a_pair_with_evidence_is_not(near: Path) -> None:
    conn = open_read_only(str(near))
    try:
        got = measure.transfers(conn)
    finally:
        conn.close()
    assert got["near_miss_pairs"] == 2 and got["near_miss_shared_ref"] == 1


def test_confirmed_pairs_that_share_a_reference_number_are_counted(near: Path) -> None:
    conn = open_read_only(str(near))
    try:
        got = measure.transfers(conn)
    finally:
        conn.close()
    assert got["confirmed_pairs"] == 2 and got["confirmed_shared_ref"] == 1


def test_a_blank_reference_is_not_shared(tmp_path: Path) -> None:
    path = tmp_path / "blank.db"
    conn = connect(str(path))
    a, b = add_account(conn), add_account(conn, name="Test Current Two")
    add_rows(conn, a, b, 1_000, ref="")
    add_rows(conn, a, b, 2_000, ref=None)
    conn.close()
    conn = open_read_only(str(path))
    try:
        got = measure.transfers(conn)
    finally:
        conn.close()
    assert got["near_miss_pairs"] == 2 and got["near_miss_shared_ref"] == 0


def add_series(conn: sqlite3.Connection, account: int, party: int, amount: int, status: str) -> None:
    conn.execute(
        "INSERT INTO recurring_series (account_id, party_id, direction, cadence, expected_amount_paise, status,"
        " created_at, decided_at) VALUES (?, ?, 'debit', 'monthly', ?, ?, ?, ?)",
        (account, party, amount, status, NOW, None if status == "suggested" else NOW))


@pytest.fixture
def series(tmp_path: Path) -> Path:
    """Recurring series: 2 suggested, 3 confirmed, 1 dismissed."""
    path = tmp_path / "series.db"
    conn = connect(str(path))
    account, party = add_account(conn), add_party(conn)
    for amount, status in [(1_000, "suggested"), (2_000, "suggested"), (3_000, "confirmed"), (4_000, "confirmed"),
                           (5_000, "confirmed"), (6_000, "dismissed")]:
        add_series(conn, account, party, amount, status)
    conn.close()
    return path


def test_recurring_counts_the_series_by_decision_and_the_share_wrong(series: Path) -> None:
    conn = open_read_only(str(series))
    try:
        got = measure.recurring(conn)
        assert got.items() >= {"suggested": 2, "confirmed": 3, "dismissed": 1, "share_wrong_pct": 25.0}.items()
    finally:
        conn.close()


def test_the_share_wrong_is_left_out_until_something_is_decided(copy: Path) -> None:
    conn = open_read_only(str(copy))
    try:
        got = measure.recurring(conn)
        assert got.items() >= {"suggested": 0, "confirmed": 0, "dismissed": 0}.items()
        assert "share_wrong_pct" not in got
    finally:
        conn.close()


def test_the_recurring_counts_are_printed_and_saved(series: Path, tmp_path: Path,
                                                    capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert measure.main(["recurring", "--db", str(series), "--out", str(out)]) == 0
    assert "share_wrong_pct: 25.0" in capsys.readouterr().out
    saved = json.loads((out / f"measure-{date.today().isoformat()}.json").read_text(encoding="utf-8"))
    assert saved["recurring"]["dismissed"] == 1


def add_paid_series(conn: sqlite3.Connection, account: int, party: int, months: list[str]) -> None:
    """A confirmed monthly series due on the 5th, with a payment on each of `months` (YYYY-MM)."""
    sid = insert(conn, "INSERT INTO recurring_series (account_id, party_id, direction, cadence, due_day,"
                 " expected_amount_paise, status, created_at, decided_at) VALUES (?, ?, 'debit', 'monthly', 5, 100000,"
                 " 'confirmed', ?, ?)", (account, party, NOW, NOW))
    for month in months:
        row = add_txn(conn, account, "debit", 100_000, f"{month}-05", narration=f"BILL {party} {month}")
        conn.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (party, row))
        conn.execute("INSERT INTO recurring_series_txn (transaction_id, series_id, account_id, direction)"
                     " VALUES (?, ?, ?, 'debit')", (row, sid, account))


def cover(conn: sqlite3.Connection, account: int, first: str, last: str) -> None:
    imp = add_import(conn, account)
    conn.execute('UPDATE "import" SET period_from = ?, period_to = ? WHERE id = ?', (first, last, imp))


@pytest.fixture
def missed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """On 20 Sep, three monthly bills due on the 5th. The first account has no statement after August, so its
    missing September payment is unknown; the second has one through September, so its miss is real; the third
    is paid. One more payee has a bill that changes each month and is in no series."""
    monkeypatch.setattr(recurring_service, "today", lambda: date(2026, 9, 20))
    path = tmp_path / "missed.db"
    conn = connect(str(path))
    a, b = add_account(conn), add_account(conn, name="Test Current Two")
    p1, p2, p3, p4, p5 = (add_party(conn, f"Test Payee {n}") for n in range(1, 6))
    cover(conn, a, "2026-06-01", "2026-08-31")
    cover(conn, b, "2026-06-01", "2026-09-30")
    add_paid_series(conn, a, p1, ["2026-06", "2026-07", "2026-08"])
    add_paid_series(conn, b, p2, ["2026-06", "2026-07", "2026-08"])
    add_paid_series(conn, b, p3, ["2026-06", "2026-07", "2026-08", "2026-09"])
    for month, amount in [("01", 118_000), ("02", 130_000), ("03", 142_000)]:
        row = add_txn(conn, b, "debit", amount, f"2026-{month}-05", narration=f"ELECTRIC {month}")
        conn.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (p4, row))
    row = add_txn(conn, b, "debit", 500_000, "2026-02-12", narration="ONE OFF")
    conn.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (p5, row))
    conn.close()
    return path


def test_a_missed_payment_where_no_statement_covers_the_date_is_a_false_miss(missed: Path) -> None:
    conn = open_read_only(str(missed))
    try:
        got = measure.recurring(conn)
    finally:
        conn.close()
    assert got["missed_series"] == 2 and got["false_missed"] == 1


def test_bills_that_change_amount_and_are_in_no_series_are_possible_misses(missed: Path) -> None:
    conn = open_read_only(str(missed))
    try:
        assert measure.recurring(conn)["possible_miss_groups"] == 1
    finally:
        conn.close()


def test_a_series_with_a_real_miss_and_an_unknown_one_is_not_a_false_miss(missed: Path,
                                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recurring_service, "today", lambda: date(2026, 10, 20))
    conn = open_read_only(str(missed))
    try:
        got = measure.recurring(conn)
    finally:
        conn.close()
    assert got["missed_series"] == 3 and got["false_missed"] == 2  # the paid bill's October payment has no statement either; the second account still has a real miss


PAT = "UPI-TEST PAT ONE-PAT.ONE@OKTEST-TEST0000001-612345678901-RENT"


@pytest.fixture
def hand_set(tmp_path: Path) -> Path:
    """One payee paid 500 each month: 3 rows still name the payee and 2 were given to a person by hand, so the
    payee's payments split in two. A third person row has an amount of its own, and one row was set to nobody.
    A series is held under the person."""
    path = tmp_path / "hand_set.db"
    conn = connect(str(path))
    account = add_account(conn)
    payee, pat = add_party(conn, "Test Payee"), add_party(conn, "Test Pat", "person")
    conn.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, 'vpa', 'pat.one@oktest', 'auto')",
                 (payee,))
    for month, amount, party, source in [("01", 50_000, payee, "auto"), ("02", 50_000, payee, "auto"),
                                         ("03", 50_000, payee, "auto"), ("04", 50_000, pat, "manual"),
                                         ("05", 50_000, pat, "manual"), ("06", 70_000, pat, "manual"),
                                         ("07", 30_000, None, "manual")]:
        row = add_txn(conn, account, "debit", amount, f"2026-{month}-05", narration=PAT)
        conn.execute('UPDATE "transaction" SET party_id = ?, party_source = ? WHERE id = ?', (party, source, row))
    add_series(conn, account, pat, 50_000, "confirmed")
    add_series(conn, account, payee, 50_000, "suggested")
    conn.close()
    return path


def test_recurring_counts_the_rows_a_person_was_chosen_for_and_the_series_it_splits(hand_set: Path) -> None:
    conn = open_read_only(str(hand_set))
    try:
        got = measure.recurring(conn)
    finally:
        conn.close()
    assert got.items() >= {"hand_set_persons": 3, "hand_set_nobody": 1, "series_under_a_person": 1,
                           "series_split_by_person": 1}.items()


def test_a_person_chosen_for_every_payment_of_an_amount_splits_nothing(tmp_path: Path) -> None:
    path = tmp_path / "whole.db"
    conn = connect(str(path))
    account = add_account(conn)
    payee, pat = add_party(conn, "Test Payee"), add_party(conn, "Test Pat", "person")
    conn.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, 'vpa', 'pat.one@oktest', 'auto')",
                 (payee,))
    for month in ("01", "02"):
        row = add_txn(conn, account, "debit", 50_000, f"2026-{month}-05", narration=PAT)
        conn.execute("UPDATE \"transaction\" SET party_id = ?, party_source = 'manual' WHERE id = ?", (pat, row))
    conn.close()
    conn = open_read_only(str(path))
    try:
        got = measure.recurring(conn)
    finally:
        conn.close()
    assert got["hand_set_persons"] == 2 and got["series_split_by_person"] == 0


def test_the_person_counts_are_numbers_only(hand_set: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert measure.main(["recurring", "--db", str(hand_set), "--out", str(out)]) == 0
    shown = capsys.readouterr().out
    saved = (out / f"measure-{date.today().isoformat()}.json").read_text(encoding="utf-8")
    for text in (shown, saved):
        assert "PAT" not in text and "Test Pat" not in text and "Test Payee" not in text


def vpa_narration(handle: str) -> str:
    return f"UPI-TEST SHOP-{handle.upper()}-TEST0000001-612345678901-NOTE"


@pytest.fixture
def handles(tmp_path: Path) -> Path:
    """Four rows of one UPI ID, two of another, two of a third (a tie), one of a fourth; a row without a UPI ID and
    a row with a secret narration; three rows from two phone-number IDs."""
    path = tmp_path / "handles.db"
    conn = connect(str(path))
    account = add_account(conn, name="Test Savings Secret")
    for handle, rows in [("zomato.order@testbank", 4), ("eternalpay@testbank", 2), ("swiggy.one@testbank", 2),
                         ("book.show@testbank", 1), ("9000000001@testbank", 2), ("9000000002@testbank", 1)]:
        for n in range(rows):
            add_txn(conn, account, narration=vpa_narration(handle), balance=1_000 * (len(handle) + n))
    add_txn(conn, account, narration="ATM WDL TEST BRANCH 000321")
    add_txn(conn, account, narration=SECRET)
    conn.close()
    return path


def test_the_upi_ids_come_most_frequent_first_with_their_row_counts(handles: Path,
                                                                    capsys: pytest.CaptureFixture[str]) -> None:
    assert measure.main(["entities", "--db", str(handles)]) == 0
    lines = [line.strip() for line in capsys.readouterr().out.splitlines()]
    listed = [line for line in lines if "@" in line]
    assert listed == ["zomato.order@testbank: 4", "eternalpay@testbank: 2", "swiggy.one@testbank: 2",
                      "book.show@testbank: 1"]


def test_only_the_top_upi_ids_are_listed_and_the_total_says_how_many_there_are(
        handles: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert measure.main(["entities", "--db", str(handles), "--top", "2"]) == 0
    shown = capsys.readouterr().out
    assert "zomato.order@testbank: 4" in shown and "swiggy.one@testbank" not in shown and "book.show" not in shown
    assert "distinct_upi_ids: 4" in shown and "rows_with_upi_id: 12" in shown


def test_phone_number_ids_are_counted_but_never_shown(handles: Path, capsys: pytest.CaptureFixture[str]) -> None:
    measure.main(["entities", "--db", str(handles)])
    shown = capsys.readouterr().out
    assert "phone_number_rows: 3" in shown and "9000000001" not in shown and "9000000002" not in shown


def test_the_entities_report_prints_no_narration_or_account_name(handles: Path,
                                                                 capsys: pytest.CaptureFixture[str]) -> None:
    measure.main(["entities", "--db", str(handles)])
    shown = capsys.readouterr().out
    assert SECRET not in shown and "Secret" not in shown and "BRANCH" not in shown and "TEST SHOP" not in shown


def test_the_entities_report_writes_no_file(handles: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                            capsys: pytest.CaptureFixture[str]) -> None:
    def refuse(*_: object, **__: object) -> Path:
        raise AssertionError("the entities report must not be saved")

    monkeypatch.setattr(measure, "save", refuse)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    before = handles.read_bytes()
    assert measure.main(["entities", "--db", str(handles), "--out", str(tmp_path / "out")]) == 0
    assert "saved to" not in capsys.readouterr().out
    assert not (tmp_path / "out").exists() and list(work.iterdir()) == [] and handles.read_bytes() == before


def test_a_missing_database_is_reported_for_entities_too(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert measure.main(["entities", "--db", str(missing)]) == 1
    assert "No database" in capsys.readouterr().out and not missing.exists()


def test_a_database_without_upi_ids_gives_zero_counts(copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert measure.main(["entities", "--db", str(copy)]) == 0
    shown = capsys.readouterr().out
    assert "rows_with_upi_id: 0" in shown and "distinct_upi_ids: 0" in shown


LISTED = """entities:
  - {key: zomato, name: Zomato, type: merchant, vpa_patterns: [zomato*, eternal*, unused*]}
  - {key: swiggy, name: Swiggy, type: merchant, vpa_patterns: [swiggy*], keywords: [swiggy]}
"""


@pytest.fixture
def listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "entities.yaml"
    path.write_text(LISTED, encoding="utf-8")
    monkeypatch.setattr(entities, "ENTITIES_FILE", path)
    return path


def test_each_term_of_the_business_list_shows_how_many_rows_it_catches(
        handles: Path, listed: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert measure.main(["entities", "--db", str(handles)]) == 0
    shown = capsys.readouterr().out
    for line in ("zomato vpa_pattern zomato*: 4", "zomato vpa_pattern eternal*: 2", "zomato vpa_pattern unused*: 0",
                 "swiggy vpa_pattern swiggy*: 2", "swiggy keyword swiggy: 0", "zomato alias zomato: 0",
                 "rows_in_a_known_business: 8"):
        assert line in shown


def test_a_row_is_counted_once_for_the_term_that_decided_it(tmp_path: Path, listed: Path) -> None:
    path = tmp_path / "once.db"
    conn = connect(str(path))
    add_txn(conn, add_account(conn), narration="UPI-SWIGGY LIMITED-swiggy.one@testbank-TEST0000001-612345678901-N")
    conn.close()
    conn = open_read_only(str(path))
    try:
        known = entities.read_entities(listed)
        assert isinstance(known, entities.Entities)
        caught = measure.business_catches(conn, known)
    finally:
        conn.close()
    assert caught["swiggy vpa_pattern swiggy*"] == 1 and caught["swiggy keyword swiggy"] == 0


def test_a_broken_business_list_is_reported_and_the_rest_still_prints(
        handles: Path, listed: Path, capsys: pytest.CaptureFixture[str]) -> None:
    listed.write_text("entities:\n  - {key: shopone, name: Shop One, type: merchant, vpa_patterns: [abc*]}\n", encoding="utf-8")
    assert measure.main(["entities", "--db", str(handles)]) == 0
    shown = capsys.readouterr().out
    assert "entities.yaml has a problem on line 2" in shown and "zomato.order@testbank: 4" in shown


@pytest.fixture
def named(tmp_path: Path) -> Path:
    """Payees whose names pair up: two people, two shops and a bank, plus names that must never be printed."""
    path = tmp_path / "named.db"
    conn = connect(str(path))
    for name, kind in [("Test Ravi Kumar", "person"), ("TEST RAVI KUMAR", "person"), ("Kumar Test Ravi", "person"),
                       ("Test Meena Iyer", "person"), ("Test Cafe Bakery", "merchant"), ("Test Bakery Cafe", "merchant"),
                       ("Test Lonely Shop", "merchant"), ("Test Bank Ltd", "institution")]:
        add_party(conn, name, kind)
    conn.close()
    return path


def test_the_pairs_report_counts_each_kind(named: Path) -> None:
    conn = open_read_only(str(named))
    try:
        got = measure.pairs(conn)
    finally:
        conn.close()
    assert {k: v for k, v in got.items() if k != "seconds"} == {
        "person_payees": 4, "person_pairs_level_1": 1, "person_pairs_level_2": 2, "person_in_a_pair": 3,
        "merchant_payees": 3, "merchant_pairs_level_1": 0, "merchant_pairs_level_2": 1, "merchant_in_a_pair": 2,
        "institution_payees": 1, "institution_pairs_level_1": 0, "institution_pairs_level_2": 0,
        "institution_in_a_pair": 0}
    assert got["seconds"] >= 0


def test_the_pairs_report_prints_and_saves_numbers_only(named: Path, tmp_path: Path,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "out"
    assert measure.main(["pairs", "--db", str(named), "--out", str(out)]) == 0
    shown = capsys.readouterr().out
    saved = (out / f"measure-{date.today().isoformat()}.json").read_text(encoding="utf-8")
    for text in (shown, saved):
        assert "Ravi" not in text and "RAVI" not in text and "Bakery" not in text and "Bank" not in text
    assert "person_pairs_level_2: 2" in shown and json.loads(saved)["pairs"]["merchant_payees"] == 3


def test_the_pairs_report_leaves_the_database_alone(named: Path, tmp_path: Path) -> None:
    before = named.read_bytes()
    measure.main(["pairs", "--db", str(named), "--out", str(tmp_path / "out")])
    assert named.read_bytes() == before


CURRENT_RULES = """
categories:
  - key: groceries
    label: Groceries
    kind: expense
    keywords: [grocer]
  - key: credit_card_payment
    label: Credit card payment
    kind: transfer
    keywords: [card bill]
    exclude_from_spend: true
"""
PROPOSED_RULES = """
categories:
  - key: groceries
    label: Grocery
    kind: expense
    keywords: [grocer]
  - key: credit_card_payment
    label: Credit card bill
    kind: expense
    keywords: [card bill]
  - key: fund_transfers
    label: Fund transfers
    kind: expense
    channels: [NEFT, RTGS, IMPS]
"""
NEFT = "NEFT DR-TEST0000001-TEST PERSON ONE-NOTE"


def set_category(conn: sqlite3.Connection, txn: int, key: str, source: str) -> None:
    conn.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', (key, source, txn))


@pytest.fixture
def categorised(tmp_path: Path) -> Path:
    """Seven rows. The card bill and the unmatched NEFT debits move under PROPOSED_RULES; the hand-set NEFT row and
    the confirmed transfer stay where they are or out of spends."""
    path = tmp_path / "categorised.db"
    conn = connect(str(path))
    a, b = add_account(conn), add_account(conn, name="Test Current Two")
    bill = add_txn(conn, a, amount=10_000, date="2026-01-05", narration="TEST CARD BILL PAYMENT")
    grocer = add_txn(conn, a, amount=20_000, date="2026-01-06", narration="TEST GROCER ONE")
    add_txn(conn, a, amount=30_000, date="2026-02-03", narration=NEFT + " 1")
    by_hand = add_txn(conn, a, amount=5_000, date="2026-02-04", narration=NEFT + " 2")
    add_txn(conn, a, amount=7_000, date="2026-02-05", narration="TEST SOMETHING ELSE")
    own = add_txn(conn, a, amount=40_000, date="2026-02-06", narration=NEFT + " 3")
    credit = add_txn(conn, b, "credit", amount=40_000, date="2026-02-06", narration="TEST CREDIT")
    add_link(conn, a, b, 40_000, own, credit, "confirmed")
    set_category(conn, bill, "credit_card_payment", "rule")
    set_category(conn, grocer, "groceries", "rule")
    set_category(conn, by_hand, "groceries", "manual")
    conn.close()
    return path


def category_report(path: Path) -> measure.Counts:
    conn = open_read_only(str(path))
    try:
        return measure.categories(conn, parse_categories(CURRENT_RULES), parse_categories(PROPOSED_RULES))
    finally:
        conn.close()


def test_the_categories_report_counts_rows_per_category_before_and_after(categorised: Path) -> None:
    got = category_report(categorised)
    assert got["rows"] == 7 and got["hand_set_rows"] == 1
    assert {k: v for k, v in got.items() if k.startswith("rows before ")} == {
        "rows before credit_card_payment": 1, "rows before groceries": 2, "rows before none": 4}
    assert {k: v for k, v in got.items() if k.startswith("rows after ")} == {
        "rows after credit_card_payment": 1, "rows after groceries": 2, "rows after fund_transfers": 2,
        "rows after none": 2}


def test_the_categories_report_counts_the_rows_that_would_move(categorised: Path) -> None:
    got = category_report(categorised)
    assert got["rows_that_change"] == 2
    assert {k: v for k, v in got.items() if k.startswith("moved ")} == {"moved none to fund_transfers": 2}


def test_a_hand_set_row_keeps_its_category_and_a_confirmed_transfer_is_no_spend(categorised: Path) -> None:
    got = category_report(categorised)
    assert got["rows after groceries"] == 2  # the grocer and the hand-set NEFT row
    assert got["spend_paise before 2026-01"] == 20_000 and got["spend_paise after 2026-01"] == 30_000
    assert got["spend_paise before 2026-02"] == got["spend_paise after 2026-02"] == 42_000


def test_the_categories_report_prints_and_saves_numbers_only(categorised: Path, tmp_path: Path,
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    rules = tmp_path / "proposed.yaml"
    rules.write_text(PROPOSED_RULES, encoding="utf-8")
    out = tmp_path / "out"
    before = categorised.read_bytes()
    assert measure.main(["categories", "--db", str(categorised), "--rules", str(rules), "--out", str(out)]) == 0
    shown = capsys.readouterr().out
    saved = (out / f"measure-{date.today().isoformat()}.json").read_text(encoding="utf-8")
    for text in (shown, saved):
        assert "GROCER" not in text and "PERSON" not in text and "CARD BILL" not in text
    assert "moved none to fund_transfers: 2" in shown and "categories" in json.loads(saved)
    assert categorised.read_bytes() == before


def test_the_categories_report_needs_a_proposed_file(categorised: Path, tmp_path: Path,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    assert measure.main(["categories", "--db", str(categorised), "--out", str(tmp_path / "out")]) == 1
    assert "--rules" in capsys.readouterr().out
    broken = tmp_path / "broken.yaml"
    broken.write_text("categories: [", encoding="utf-8")
    assert measure.main(["categories", "--db", str(categorised), "--rules", str(broken), "--out", str(tmp_path / "out")]) == 1
    assert "broken.yaml" in capsys.readouterr().out and not (tmp_path / "out").exists()


VOCAB_RULES = """
categories:
  - key: food
    label: Food
    kind: expense
    keywords: [cafe]
  - key: groceries
    label: Groceries
    kind: expense
    keywords: [grocer]
"""


def upi(name: str, note: str = "NOTE") -> str:
    return f"UPI-{name}-{name.replace(' ', '')}@TESTBANK-TEST0000001-123456789012-{note}"


@pytest.fixture
def worded(tmp_path: Path) -> Path:
    """Hand-set rows, all invented: a word that explains twelve groceries the rules miss, a word that is mixed, a word
    that would steal correct rows, a person's name, a word only in a note, and untagged rows."""
    path = tmp_path / "worded.db"
    conn = connect(str(path))
    acc = add_account(conn)
    person = add_party(conn, "Test Person Alpha", "person")

    paid = iter(range(1000, 9000))

    def rows(n: int, narration: str, key: str | None, party: int | None = None) -> None:
        for _ in range(n):
            t = add_txn(conn, acc, amount=next(paid), narration=narration)
            if key:
                set_category(conn, t, key, "manual")
            if party:
                conn.execute('UPDATE "transaction" SET party_id = ? WHERE id = ?', (party, t))

    rows(12, upi("FRESHMART"), "groceries")
    rows(6, upi("TASTYBITE"), "food")
    rows(3, upi("TASTYBITE"), "groceries")
    rows(6, upi("OMEGA"), "food")
    rows(3, "OMEGA GROCER", "groceries")
    rows(6, "TEST GROCER SHOP", "groceries")
    rows(8, upi("ALPHA PAL"), "food", person)
    rows(8, upi("PLAINSHOP", "SECRETNOTE"), "food")
    rows(6, upi("FRESH24"), "groceries")
    rows(6, "BLUEBOOKS STORE", None)
    conn.close()
    return path


def vocabulary(path: Path, **kw: float) -> measure.Vocabulary:
    conn = open_read_only(str(path))
    try:
        return measure.vocabulary(conn, parse_categories(VOCAB_RULES), min_rows=3, **kw)
    finally:
        conn.close()


def test_a_word_that_explains_rows_the_rules_miss_is_a_candidate_for_its_category(worded: Path) -> None:
    got = vocabulary(worded)
    found = {(c.word, c.key) for c in got.candidates}
    assert ("freshmart", "groceries") in found and ("plainshop", "food") in found
    top = next(c for c in got.candidates if c.word == "freshmart")
    assert top.fixed == 12 and top.broken == 0 and top.test_broken == 0 and top.test_fixed <= 12


def test_a_word_the_rules_already_know_or_that_would_break_rows_is_not_offered(worded: Path) -> None:
    got = vocabulary(worded)
    words = {c.word for c in got.candidates}
    assert "grocer" not in words and "omega" not in words and "tastybite" not in words


def test_a_mixed_word_is_listed_with_how_its_rows_split(worded: Path) -> None:
    got = vocabulary(worded)
    mixed = dict(got.mixed)
    assert mixed["tastybite"] == {"food": 6, "groceries": 3}
    assert mixed["omega"] == {"food": 6, "groceries": 3}


def test_a_person_a_note_and_a_word_with_digits_never_appear(worded: Path) -> None:
    got = vocabulary(worded)
    shown = {c.word for c in got.candidates} | {w for w, _ in got.mixed} | {w for w, _ in got.untagged}
    assert not shown & {"alpha", "pal", "secretnote", "fresh24"}
    assert all(w.isalpha() and len(w) >= 3 for w in shown)


def test_the_words_of_rows_no_rule_tagged_are_counted(worded: Path) -> None:
    got = vocabulary(worded)
    assert dict(got.untagged)["bluebooks"] == 6


def test_the_vocabulary_report_prints_words_and_saves_nothing(worded: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                               capsys: pytest.CaptureFixture[str]) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("the vocabulary report must not be saved")

    monkeypatch.setattr(measure, "save", refuse)
    before = worded.read_bytes()
    assert measure.main(["vocabulary", "--db", str(worded), "--min-rows", "3", "--out", str(tmp_path / "out")]) == 0
    shown = capsys.readouterr().out
    assert "freshmart" in shown and "bluebooks" in shown
    for hidden in ("ALPHA", "alpha", "SECRETNOTE", "secretnote", "TEST0000001", "123456789012", "1000"):
        assert hidden not in shown
    assert worded.read_bytes() == before and not (tmp_path / "out").exists()
