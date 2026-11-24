"""An invented ledger and two versions of its rules, for the tests of the rules services. All data is invented."""

import sqlite3
from pathlib import Path

from app.categorize import Categories, parse_categories
from app.repo import rules as repo
from app.rules.legacy import ruleset_from_categories
from app.rules.ruleset import RuleSet
from app.services import rules_seed
from app.services.categories import recategorize
from tests.repo.conftest import add_account, add_txn

A = """
categories:
  - {key: food, label: Food, kind: expense, keywords: [swiggy]}
  - {key: shopping, label: Shopping, kind: expense, keywords: [amazon]}
  - {key: salary, label: Salary, kind: income, keywords: [payroll]}
  - {key: fund_transfers, label: Fund transfers, kind: expense, channels: [IMPS]}
  - {key: self_transfer, label: Self transfer, kind: transfer, exclude_from_spend: true}
"""
# B: two more places to spend (zomato, flipkart) and a new category (uber); swiggy and amazon stay where they are.
B = """
categories:
  - {key: food, label: Food, kind: expense, keywords: [swiggy, zomato]}
  - {key: shopping, label: Shopping, kind: expense, keywords: [amazon, flipkart]}
  - {key: transport, label: Transport, kind: expense, keywords: [uber]}
  - {key: salary, label: Salary, kind: income, keywords: [payroll]}
  - {key: fund_transfers, label: Fund transfers, kind: expense, channels: [IMPS]}
  - {key: self_transfer, label: Self transfer, kind: transfer, exclude_from_spend: true}
"""
# C: B with swiggy moved from food to a category of its own.
C = B.replace("keywords: [swiggy, zomato]", "keywords: [zomato]").replace(
    "  - {key: salary", "  - {key: delivery, label: Delivery, kind: expense, keywords: [swiggy]}\n  - {key: salary")

NARRATIONS = {
    "swiggy": "UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-4281570{n:05d}-ORDER",
    "zomato": "UPI-ZOMATO-ZOMATO@OKAXIS-UTIB0000002-4281571{n:05d}-ORDER",
    "flipkart": "UPI-FLIPKART-FLIPKART@AXL-UTIB0000003-4281572{n:05d}-ORDER",
    "uber": "UPI-UBER INDIA-UBER@HDFCBANK-HDFC0000001-4281573{n:05d}-RIDE",
    "other": "UPI-TEST PERSON TWO-PERSON2@OKSBI-SBIN0000001-4281574{n:05d}-LUNCH",
}


def cats(text: str) -> Categories:
    return parse_categories(text)


def rs(text: str) -> RuleSet:
    return ruleset_from_categories(cats(text))


def ledger(db: sqlite3.Connection, tmp_path: Path, per_kind: int = 4) -> list[int]:
    """Rules A stored and active, and `per_kind` rows of each kind of narration categorised by them. Returns the row ids,
    oldest first."""
    p = tmp_path / "a.yaml"
    p.write_text(A, encoding="utf-8")
    rules_seed.import_categories(db, p)
    acc = add_account(db)
    ids = [add_txn(db, acc, narration=NARRATIONS[kind].format(n=i), date=f"2026-02-{i + 1:02d}", amount=1000 + i)
           for i in range(per_kind) for kind in NARRATIONS]
    recategorize(db, cats(A))
    return ids


def table(db: sqlite3.Connection) -> list[tuple[object, ...]]:
    return db.execute('SELECT id, category_key, category_source, channel FROM "transaction" ORDER BY id').fetchall()


def categories_of(db: sqlite3.Connection) -> dict[int, tuple[str | None, str]]:
    return {i: (k, s) for i, k, s in db.execute('SELECT id, category_key, category_source FROM "transaction"')}


def active_id(db: sqlite3.Connection) -> int:
    info = repo.active_info(db)
    assert info is not None
    return info.id
