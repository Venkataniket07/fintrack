"""repo/transactions: the walk by id a run resumes from, and the guarded write of a rules run. Invented data only."""

import sqlite3

import pytest

from app.repo import transactions as tx
from app.repo.transactions import RuleMove
from tests.repo.conftest import add_account, add_txn


def ids(db: sqlite3.Connection, n: int = 5) -> list[int]:
    acc = add_account(db)
    return [add_txn(db, acc, narration=f"UPI-TEST MERCHANT {i}", date=f"2026-01-0{i + 1}") for i in range(n)]


def state(db: sqlite3.Connection, txn_id: int) -> tuple[str | None, str]:
    return db.execute('SELECT category_key, category_source FROM "transaction" WHERE id = ?', (txn_id,)).fetchone()


def test_rows_are_walked_by_id_from_a_cursor_up_to_a_bound(db: sqlite3.Connection) -> None:
    a = ids(db)
    assert [t.id for t in tx.transactions_after(db, 0, 2)] == a[:2]
    assert [t.id for t in tx.transactions_after(db, a[1], 10)] == a[2:]
    assert [t.id for t in tx.transactions_after(db, a[1], 10, up_to_id=a[3])] == a[2:4]
    assert tx.transactions_after(db, a[-1], 10) == []
    assert tx.transactions_after(db, 0, 10, up_to_id=0) == []


def test_a_row_is_moved_only_while_it_holds_what_the_caller_saw(db: sqlite3.Connection) -> None:
    a, b, c, d, _ = ids(db)
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'rule' WHERE id IN (?, ?)", (a, b))
    db.execute("UPDATE \"transaction\" SET category_key = 'rent', category_source = 'manual' WHERE id = ?", (c,))
    written = tx.move_rule_categories(db, [
        RuleMove(a, "food", "rule", "shopping", "rule"),  # as seen: moved
        RuleMove(b, "rent", "rule", "shopping", "rule"),  # holds another key: left
        RuleMove(c, "rent", "rule", "shopping", "rule"),  # set by hand: left
        RuleMove(d, None, "none", "food", "rule"),  # an uncategorised row gets a rule category
    ])
    assert written == {a, d}
    assert [state(db, i) for i in (a, b, c, d)] == [
        ("shopping", "rule"), ("food", "rule"), ("rent", "manual"), ("food", "rule")]


def test_a_move_can_take_a_category_away_and_never_names_a_manual_one(db: sqlite3.Connection) -> None:
    a, *_ = ids(db)
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'rule' WHERE id = ?", (a,))
    assert tx.move_rule_categories(db, [RuleMove(a, "food", "rule", None, "none")]) == {a}
    assert state(db, a) == (None, "none")
    for bad in (RuleMove(a, None, "none", "food", "manual"), RuleMove(a, "food", "manual", None, "none")):
        with pytest.raises(ValueError):
            tx.move_rule_categories(db, [bad])


def test_moves_are_all_or_nothing(db: sqlite3.Connection) -> None:
    a, b, *_ = ids(db)
    db.execute(f"CREATE TRIGGER boom BEFORE UPDATE ON \"transaction\" WHEN NEW.id = {b} BEGIN SELECT RAISE(ABORT, 'boom'); END")
    with pytest.raises(sqlite3.DatabaseError, match="boom"):
        tx.move_rule_categories(db, [RuleMove(a, None, "none", "food", "rule"), RuleMove(b, None, "none", "food", "rule")])
    assert state(db, a) == (None, "none") and not db.in_transaction


def test_rows_added_after_a_point_are_counted(db: sqlite3.Connection) -> None:
    a = ids(db)
    assert tx.count_after(db, 0) == 5 and tx.count_after(db, a[2]) == 2 and tx.count_after(db, a[-1]) == 0
