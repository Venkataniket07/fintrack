"""A row in a confirmed transfer is categorised Self transfer, unless a rule that knows more or the user chose
another category; unlinking gives the row back to the rules. Invented data."""

import sqlite3
from pathlib import Path

import pytest

from app.categorize import Categories, parse_categories
from app.repo.db import MIGRATIONS, connect
from app.repo.transactions import get_transaction, set_manual_category
from app.services.categories import mark_confirmed_transfer, recategorize, release_confirmed_transfer
from tests.repo.conftest import add_account, add_link, add_txn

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
def cats() -> Categories:
    return parse_categories(CATS)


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


def test_a_rerun_puts_both_legs_of_a_confirmed_transfer_in_self_transfer(db: sqlite3.Connection, cats: Categories) -> None:
    p = Pair(db, "confirmed")
    recategorize(db, cats)
    assert state(db, p.debit) == ("self_transfer", "rule")  # the rules alone say Fund transfers for this debit
    assert state(db, p.credit) == ("self_transfer", "rule")  # and nothing for this credit


def test_a_suggested_transfer_changes_nothing(db: sqlite3.Connection, cats: Categories) -> None:
    p = Pair(db, "suggested")
    recategorize(db, cats)
    assert state(db, p.debit) == ("fund_transfers", "rule")
    assert state(db, p.credit) == (None, "none")


def test_a_category_the_user_chose_is_kept(db: sqlite3.Connection, cats: Categories) -> None:
    p = Pair(db, "confirmed")
    set_manual_category(db, p.debit, "auto_sweep")
    recategorize(db, cats)
    assert state(db, p.debit) == ("auto_sweep", "manual")
    assert state(db, p.credit) == ("self_transfer", "rule")


def test_a_rule_that_knows_more_than_fund_transfers_is_kept(db: sqlite3.Connection, cats: Categories) -> None:
    p = Pair(db, "confirmed", debit=SWEEP)
    recategorize(db, cats)
    assert state(db, p.debit) == ("auto_sweep", "rule")


def test_marking_leaves_a_row_alone_when_the_file_has_no_self_transfer(db: sqlite3.Connection) -> None:
    p = Pair(db, "confirmed")
    no_self = parse_categories("categories:\n  - {key: food, label: Food, kind: expense, keywords: [swiggy]}")
    mark_confirmed_transfer(db, [p.debit, p.credit], no_self)
    assert state(db, p.debit) == (None, "none")


def test_releasing_gives_a_row_back_to_the_rules(db: sqlite3.Connection, cats: Categories) -> None:
    p = Pair(db, "confirmed")
    mark_confirmed_transfer(db, [p.debit, p.credit], cats)
    release_confirmed_transfer(db, [p.debit, p.credit], cats)
    assert state(db, p.debit) == ("fund_transfers", "rule")
    assert state(db, p.credit) == (None, "none")


def test_releasing_keeps_a_self_transfer_the_user_chose(db: sqlite3.Connection, cats: Categories) -> None:
    p = Pair(db, "confirmed")
    set_manual_category(db, p.debit, "self_transfer")
    release_confirmed_transfer(db, [p.debit, p.credit], cats)
    assert state(db, p.debit) == ("self_transfer", "manual")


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
