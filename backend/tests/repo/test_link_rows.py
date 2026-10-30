"""repo.transactions.link_rows: the rows of chosen payees, as the link screen lists them. All data is invented."""

import sqlite3

from app.repo import transactions
from tests.repo.conftest import add_account, add_import, add_party, add_txn, attach


def give(db: sqlite3.Connection, txn: int, payee: int | None = None, person: int | None = None,
         source: str | None = None) -> None:
    db.execute('UPDATE "transaction" SET party_id = ?, party_source = \'auto\', person_id = ?, person_source = ? WHERE id = ?',
               (payee, person, source, txn))


def test_only_the_rows_of_the_chosen_payees_newest_first(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    a, b, other = add_party(db, "Test Payee A"), add_party(db, "Test Payee B"), add_party(db, "Test Payee C")
    old, new, mid, skipped = (add_txn(db, acc, date=d, balance=n) for n, d in enumerate(
        ("2026-01-01", "2026-03-01", "2026-02-01", "2026-02-15")))
    for txn, payee in ((old, a), (new, a), (mid, b), (skipped, other)):
        give(db, txn, payee)
    assert [r.id for r in transactions.link_rows(db, [a, b])] == [new, mid, old]


def test_a_row_shows_once_however_many_imports_or_clues_it_has(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    payee = add_party(db, "Test Payee A")
    for vpa in ("one@testbank", "two@testbank"):
        db.execute("INSERT INTO party_alias (party_id, kind, value, source) VALUES (?, 'vpa', ?, 'auto')", (payee, vpa))
    txn = add_txn(db, acc)
    give(db, txn, payee)
    for kind in ("xlsx", "pdf"):
        attach(db, add_import(db, acc, kind), txn)
    assert [r.id for r in transactions.link_rows(db, [payee, payee])] == [txn]


def test_a_row_carries_what_the_screen_lists(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    payee = add_party(db, "Test Payee A")
    txn = add_txn(db, acc, "credit", 2500, "2026-02-03", narration="UPI-TEST PAYEE A-one@testbank-REF1")
    give(db, txn, payee)
    (r,) = transactions.link_rows(db, [payee])
    assert (r.id, r.payee_id, r.payee_name, r.txn_date, r.direction, r.amount_paise, r.narration) == (
        txn, payee, "Test Payee A", "2026-02-03", "credit", 2500, "UPI-TEST PAYEE A-one@testbank-REF1")
    assert (r.person_id, r.person_name, r.person_source) == (None, None, None)


def test_a_row_names_its_current_person_and_how_it_was_set(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    payee, amy = add_party(db, "Test Payee A"), add_party(db, "Amy Test", "person")
    by_hand, linked, nobody = (add_txn(db, acc, balance=n) for n in range(3))
    give(db, by_hand, payee, amy, "manual")
    give(db, linked, payee, amy, "link")
    give(db, nobody, payee, None, "manual")
    got = {r.id: (r.person_id, r.person_name, r.person_source) for r in transactions.link_rows(db, [payee])}
    assert got == {by_hand: (amy, "Amy Test", "manual"), linked: (amy, "Amy Test", "link"),
                   nobody: (None, None, "manual")}


def test_rows_of_no_payee_or_a_missing_one_are_none(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    give(db, add_txn(db, acc), None)
    assert transactions.link_rows(db, []) == []
    assert transactions.link_rows(db, [999]) == []


def test_many_payees_at_once_stay_under_the_variable_limit(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    payee = add_party(db, "Test Payee A")
    txn = add_txn(db, acc)
    give(db, txn, payee)
    assert [r.id for r in transactions.link_rows(db, [*range(1000, 2200), payee])] == [txn]
