"""An invented ledger and two versions of its rules, for the tests of the rules services. All data is invented."""

import sqlite3
from pathlib import Path

from app.categorize import Categories, parse_categories
from app.narration import parse
from app.repo import rules as repo
from app.repo.transactions import CategoryUpdate, list_transactions, set_categories
from app.repo.transfers import confirmed_leg_ids
from app.rules.legacy import ruleset_from_categories
from app.rules.ruleset import RuleSet
from app.services import active_rules, rules_seed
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


def store(db: sqlite3.Connection, text: str) -> None:
    """The rules `text` is written in, as the active ruleset (rows keep their categories)."""
    rules = rs(text)
    info = repo.find_by_checksum(db, rules.checksum()) or repo.create_draft(db, rules, source="user")
    if info.state == "draft":
        repo.activate(db, info.id)
    elif info.state == "retired":
        repo.reactivate(db, info.id)


def rerun(db: sqlite3.Connection) -> None:
    """Run the active rules over every row not set by hand, as an apply of the same rules would."""
    rules, legs = active_rules.current(db), confirmed_leg_ids(db)
    updates: list[CategoryUpdate] = []
    for t in list_transactions(db):
        n = parse(t.narration)
        if t.category_source == "manual":
            if n.channel != t.channel:
                updates.append(CategoryUpdate(t.id, n.channel, None, "none"))
            continue
        key, source = rules.classify(n, t.direction, t.amount_paise, t.account_id, t.txn_date)
        if t.id in legs and (own := rules.confirmed_transfer_category(key)) != key:
            key, source = own, "rule"
        if (n.channel, key, source) != (t.channel, t.category_key, t.category_source):
            updates.append(CategoryUpdate(t.id, n.channel, key, source))
    set_categories(db, updates)


def ledger(db: sqlite3.Connection, tmp_path: Path, per_kind: int = 4) -> list[int]:
    """Rules A stored and active, and `per_kind` rows of each kind of narration categorised by them. Returns the row ids,
    oldest first."""
    p = tmp_path / "a.yaml"
    p.write_text(A, encoding="utf-8")
    rules_seed.import_categories(db, p)
    acc = add_account(db)
    ids = [add_txn(db, acc, narration=NARRATIONS[kind].format(n=i), date=f"2026-02-{i + 1:02d}", amount=1000 + i)
           for i in range(per_kind) for kind in NARRATIONS]
    rerun(db)
    return ids


def table(db: sqlite3.Connection) -> list[tuple[object, ...]]:
    return db.execute('SELECT id, category_key, category_source, channel FROM "transaction" ORDER BY id').fetchall()


def categories_of(db: sqlite3.Connection) -> dict[int, tuple[str | None, str]]:
    return {i: (k, s) for i, k, s in db.execute('SELECT id, category_key, category_source FROM "transaction"')}


def active_id(db: sqlite3.Connection) -> int:
    info = repo.active_info(db)
    assert info is not None
    return info.id
