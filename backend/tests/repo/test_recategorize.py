"""Re-running the rule engine over stored rows: manual choices survive, channels are set.
All data is invented."""

import sqlite3

import pytest

from app.categorize import Categories, parse_categories
from app.repo.db import transaction
from app.repo.transactions import CategoryUpdate, list_transactions, set_categories
from app.services.categories import recategorize
from tests.repo.conftest import add_account, add_txn

CATS = """
categories:
  - {key: food, label: Food, kind: expense, keywords: [swiggy]}
  - {key: shopping, label: Shopping, kind: expense, keywords: [amazon]}
"""
SWIGGY = "UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER"
AMAZON = "UPI-AMAZON PAY-AMAZONPAY@APL-UTIB0000001-428157026992-ORDER"
FRIEND = "UPI-TEST PERSON TWO-PERSON2@OKSBI-SBIN0000001-428157027011-SWIGGY DINNER"


@pytest.fixture
def cats() -> Categories:
    return parse_categories(CATS)


def rows(db: sqlite3.Connection) -> list[tuple[str | None, str | None, str]]:
    return [(t.channel, t.category_key, t.category_source) for t in list_transactions(db)]


def three(db: sqlite3.Connection) -> list[int]:
    acc = add_account(db)
    return [add_txn(db, acc, narration=n, date=f"2026-01-0{i + 1}") for i, n in enumerate((SWIGGY, AMAZON, FRIEND))]


def test_first_run_categorizes_and_sets_channel(db: sqlite3.Connection, cats: Categories) -> None:
    three(db)
    res = recategorize(db, cats)
    assert (res.rows, res.changed, res.manual) == (3, 3, 0)
    assert rows(db) == [("UPI", "food", "rule"), ("UPI", "shopping", "rule"), ("UPI", None, "none")]
    assert recategorize(db, cats).changed == 0  # a second run changes nothing


def test_manual_rows_unchanged_after_rerun(db: sqlite3.Connection, cats: Categories) -> None:
    ids = three(db)
    recategorize(db, cats)
    db.execute("UPDATE \"transaction\" SET category_key = 'shopping', category_source = 'manual' WHERE id = ?", (ids[0],))
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'manual' WHERE id = ?", (ids[2],))
    swapped = parse_categories(CATS.replace("swiggy", "zzz").replace("amazon", "swiggy"))
    res = recategorize(db, swapped)
    assert (res.changed, res.manual) == (1, 2)
    assert rows(db) == [("UPI", "shopping", "manual"), ("UPI", None, "none"), ("UPI", "food", "manual")]


def test_set_categories_never_overwrites_manual_in_sql(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t = add_txn(db, acc, narration=SWIGGY)
    db.execute("UPDATE \"transaction\" SET category_key = 'food', category_source = 'manual' WHERE id = ?", (t,))
    set_categories(db, [CategoryUpdate(t, "UPI", "shopping", "rule")])
    assert rows(db) == [("UPI", "food", "manual")]  # the channel is not a choice, so it updates


def test_set_categories_refuses_manual_source_and_is_all_or_nothing(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t = add_txn(db, acc, narration=SWIGGY)
    with pytest.raises(ValueError, match="manual"):
        set_categories(db, [CategoryUpdate(t, "UPI", "food", "manual")])
    with pytest.raises(sqlite3.IntegrityError):  # the schema refuses a rule row without a key
        set_categories(db, [CategoryUpdate(t, "UPI", "food", "rule"), CategoryUpdate(t, "UPI", None, "rule")])
    assert rows(db) == [(None, None, "none")]


def test_set_categories_inside_an_open_transaction_follows_it(db: sqlite3.Connection) -> None:
    acc = add_account(db)
    t = add_txn(db, acc, narration=SWIGGY)
    with transaction(db):
        set_categories(db, [CategoryUpdate(t, "UPI", "food", "rule")])
    assert rows(db) == [("UPI", "food", "rule")]
    with pytest.raises(RuntimeError):
        with transaction(db):
            set_categories(db, [CategoryUpdate(t, "UPI", "shopping", "rule")])
            raise RuntimeError
    assert rows(db) == [("UPI", "food", "rule")]
