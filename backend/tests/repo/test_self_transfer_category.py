"""A row in a confirmed transfer is categorised Self transfer, unless a rule that knows more or the user chose
another category; unlinking gives the row back to the rules. Invented data."""

import sqlite3
from pathlib import Path

import pytest

from app import categorize
from app.repo.db import MIGRATIONS, connect
from app.repo import transactions
from app.repo.transactions import get_transaction, set_manual_category
from app.repo.transfers import self_transfer_ids_outside_confirmed
from app.services import active_rules
from app.services.active_rules import Active
from app.services.categories import mark_confirmed_transfer, release_confirmed_transfer, release_unlinked_transfers
from tests.repo.conftest import add_account, add_link, add_txn
from tests.repo.rules_support import rerun, store

CATS = """
categories:
  - {key: fund_transfers, label: Fund transfers, kind: expense, channels: [IMPS]}
  - {key: auto_sweep, label: Auto sweep, kind: transfer, keywords: [sweep tfr], exclude_from_spend: true}
  - {key: self_transfer, label: Self transfer, kind: transfer, exclude_from_spend: true}
"""
IMPS_OUT = "IMPS-400000000001-TEST OWNER NAME-TESTBANK-XXXXXXXX0002-TRANSFER"
IMPS_IN = "IMPS-400000000002-TEST OWNER NAME-TESTBANK-XXXXXXXX0001-TRANSFER"
SWEEP = "SWEEP TFR DR   00000001 TO 00001 TESTBR"


@pytest.fixture
def cats(db: sqlite3.Connection) -> Active:
    """The rules in force: CATS, stored."""
    store(db, CATS)
    return active_rules.current(db)


def state(db: sqlite3.Connection, txn_id: int) -> tuple[str | None, str]:
    t = get_transaction(db, txn_id)
    assert t is not None
    return t.category_key, t.category_source


class Pair:
    """A debit in one account and a credit in another, in a link of the given status."""

    def __init__(self, db: sqlite3.Connection, status: str, debit: str = IMPS_OUT) -> None:
        a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
        self.debit = add_txn(db, a, "debit", narration=debit)
        self.credit = add_txn(db, b, "credit", narration=IMPS_IN)
        self.link = add_link(db, a, b, 10000, self.debit, self.credit, status)


def test_a_rerun_puts_both_legs_of_a_confirmed_transfer_in_self_transfer(db: sqlite3.Connection, cats: Active) -> None:
    p = Pair(db, "confirmed")
    rerun(db)
    assert state(db, p.debit) == ("self_transfer", "rule")  # the rules alone say Fund transfers for this debit
    assert state(db, p.credit) == ("self_transfer", "rule")  # and nothing for this credit


def test_a_suggested_transfer_changes_nothing(db: sqlite3.Connection, cats: Active) -> None:
    p = Pair(db, "suggested")
    rerun(db)
    assert state(db, p.debit) == ("fund_transfers", "rule")
    assert state(db, p.credit) == (None, "none")


def test_a_category_the_user_chose_is_kept(db: sqlite3.Connection, cats: Active) -> None:
    p = Pair(db, "confirmed")
    set_manual_category(db, p.debit, "auto_sweep")
    rerun(db)
    assert state(db, p.debit) == ("auto_sweep", "manual")
    assert state(db, p.credit) == ("self_transfer", "rule")


def test_a_rule_that_knows_more_than_fund_transfers_is_kept(db: sqlite3.Connection, cats: Active) -> None:
    p = Pair(db, "confirmed", debit=SWEEP)
    rerun(db)
    assert state(db, p.debit) == ("auto_sweep", "rule")


def test_marking_leaves_a_row_alone_when_the_rules_have_no_self_transfer(db: sqlite3.Connection) -> None:
    p = Pair(db, "confirmed")
    store(db, "categories:\n  - {key: food, label: Food, kind: expense, keywords: [swiggy]}")
    mark_confirmed_transfer(db, [p.debit, p.credit], active_rules.current(db))
    assert state(db, p.debit) == (None, "none")


def test_releasing_gives_a_row_back_to_the_rules(db: sqlite3.Connection, cats: Active) -> None:
    p = Pair(db, "confirmed")
    mark_confirmed_transfer(db, [p.debit, p.credit], cats)
    release_confirmed_transfer(db, [p.debit, p.credit], cats)
    assert state(db, p.debit) == ("fund_transfers", "rule")
    assert state(db, p.credit) == (None, "none")


def test_releasing_keeps_a_self_transfer_the_user_chose(db: sqlite3.Connection, cats: Active) -> None:
    p = Pair(db, "confirmed")
    set_manual_category(db, p.debit, "self_transfer")
    release_confirmed_transfer(db, [p.debit, p.credit], cats)
    assert state(db, p.debit) == ("self_transfer", "manual")


def set_state(db: sqlite3.Connection, txn_id: int, key: str | None, source: str) -> None:
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', (key, source, txn_id))


def test_releasing_unlinked_rows_frees_only_a_rule_made_self_transfer_in_no_confirmed_transfer(
        db: sqlite3.Connection, cats: Active) -> None:
    still = Pair(db, "confirmed")
    gone = Pair(db, "suggested")
    chosen = Pair(db, "rejected")
    for txn in (still.debit, still.credit, gone.debit, gone.credit):
        set_state(db, txn, "self_transfer", "rule")
    set_state(db, chosen.debit, "self_transfer", "manual")
    release_unlinked_transfers(db, cats)
    assert state(db, still.debit) == state(db, still.credit) == ("self_transfer", "rule")
    assert state(db, gone.debit) == ("fund_transfers", "rule")
    assert state(db, chosen.debit) == ("self_transfer", "manual")


def test_the_rows_to_release_are_chosen_in_the_database_not_by_reading_every_row(
        db: sqlite3.Connection, cats: Active, monkeypatch: pytest.MonkeyPatch) -> None:
    gone = Pair(db, "suggested")
    set_state(db, gone.debit, "self_transfer", "rule")

    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("every row was read")

    monkeypatch.setattr(transactions, "list_transactions", refuse)
    release_unlinked_transfers(db, cats)
    assert state(db, gone.debit) == ("fund_transfers", "rule")


def test_the_selection_equals_reading_every_row_on_a_mixed_table(db: sqlite3.Connection) -> None:
    states = [(src, key) for src in ("rule", "manual") for key in ("self_transfer", "fund_transfers")] + [("none", None)]
    for status in ("confirmed", "suggested", "rejected", None):
        for source, key in states:
            if status is None:
                txn = add_txn(db, add_account(db), "debit")
            else:
                txn = Pair(db, status).debit
            set_state(db, txn, key, source)
    legs = {r[0] for r in db.execute(
        "SELECT debit_txn_id FROM transfer_link WHERE status = 'confirmed' UNION"
        " SELECT credit_txn_id FROM transfer_link WHERE status = 'confirmed'")}
    every_row = sorted(
        t.id for t in transactions.list_transactions(db)
        if t.category_key == categorize.SELF_TRANSFER and t.category_source == "rule" and t.id not in legs)
    assert every_row  # the table has rows of every kind
    assert self_transfer_ids_outside_confirmed(db, categorize.SELF_TRANSFER) == every_row


def test_migration_016_categorises_the_rows_already_in_a_confirmed_transfer(tmp_path: Path) -> None:
    folder = tmp_path / "migrations"
    folder.mkdir()
    for f in MIGRATIONS.glob("*.sql"):
        if f.name < "016":
            (folder / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    path = str(tmp_path / "v15.db")
    old = connect(path, migrations_dir=folder)
    assert old.execute("PRAGMA user_version").fetchone()[0] == 15
    a, b = add_account(old), add_account(old, "current", "Test Current", "indian_bank")
    plain, funds, sweep, chosen, offered, free = (add_txn(old, a, "debit", balance=n) for n in range(6))
    credit = add_txn(old, b, "credit")
    for txn, key, source in ((funds, "fund_transfers", "rule"), (sweep, "auto_sweep", "rule"), (chosen, "food", "manual")):
        old.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', (key, source, txn))
    add_link(old, a, b, 10000, plain, credit, "confirmed")
    add_link(old, a, b, 10000, funds, None, "confirmed")
    add_link(old, a, b, 10000, sweep, None, "confirmed")
    add_link(old, a, b, 10000, chosen, None, "confirmed")
    add_link(old, a, b, 10000, offered, None, "suggested")
    old.commit()
    old.close()
    conn = connect(path)
    try:
        assert [state(conn, t) for t in (plain, credit, funds, sweep, chosen, offered, free)] == [
            ("self_transfer", "rule"), ("self_transfer", "rule"), ("self_transfer", "rule"), ("auto_sweep", "rule"),
            ("food", "manual"), (None, "none"), (None, "none")]
    finally:
        conn.close()
