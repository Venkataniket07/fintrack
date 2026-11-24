"""services.active_rules: the categories and rules in force are the active stored ruleset. All data is invented."""

import sqlite3
from pathlib import Path

import pytest

from app import categorize
from app.narration import parse
from app.repo import rules as repo
from app.repo.db import connect, open_read_only
from app.repo.erase import erase_all_rows
from app.repo.transactions import get_transactions
from app.rules.ruleset import RuleSet
from app.services import active_rules
from app.services.categories import back_to_rules, mark_confirmed_transfer
from tests.repo.conftest import add_account, add_txn
from tests.repo.rules_support import A, B, NARRATIONS, cats, store

WITH_REFUND = A.replace("categories:\n", "refund_category: refund\ncategories:\n") + (
    "  - {key: refund, label: Refund, kind: income, keywords: [refund]}\n")
NO_FOOD = "\n".join(line for line in A.splitlines() if "key: food" not in line)


def classify(db: sqlite3.Connection, narration: str, direction: str = "debit", account: int = 1) -> tuple[str | None, str]:
    return active_rules.current(db).classify(parse(narration), direction, 1000, account, "2026-02-03")


# what is in force


def test_the_categories_are_the_active_rulesets(db: sqlite3.Connection) -> None:
    store(db, A)
    got = active_rules.categories(db)
    assert [(c.key, c.label, c.kind, c.exclude_from_spend) for c in got.items] == [
        (c.key, c.label, c.kind, c.exclude_from_spend) for c in cats(A).items]
    assert all(c.keywords == () and c.channels == () for c in got.items)


def test_a_new_active_ruleset_is_in_force_with_no_reload(db: sqlite3.Connection) -> None:
    store(db, A)
    assert classify(db, NARRATIONS["uber"].format(n=1)) == (None, "none")
    store(db, B)
    assert classify(db, NARRATIONS["uber"].format(n=1)) == ("transport", "rule")
    assert active_rules.categories(db).get("transport") is not None


def test_a_ruleset_without_a_category_is_not_in_force(db: sqlite3.Connection) -> None:
    store(db, A)
    assert active_rules.categories(db).get("food") is not None
    store(db, NO_FOOD)
    assert active_rules.categories(db).get("food") is None


def test_the_refund_category_comes_from_the_ruleset(db: sqlite3.Connection) -> None:
    store(db, WITH_REFUND)
    assert active_rules.categories(db).refund_key == "refund"


@pytest.mark.parametrize("text", [A, WITH_REFUND])
@pytest.mark.parametrize("direction", ["debit", "credit"])
def test_the_stored_rules_give_what_the_legacy_matcher_gives(db: sqlite3.Connection, text: str, direction: str) -> None:
    file_cats = cats(text)
    store(db, text)
    narrations = [n.format(n=1) for n in NARRATIONS.values()] + [
        "UPI-SWIGGY REFUND-SWIGGY@YBL-YESB0YBLUPI-428157099999-REFUND", "IMPS-428100000001-TEST PERSON-HDFC-NOTE",
        "PAYROLL TEST CO JAN", "NEFT-TEST CO-PAYROLL-JAN"]
    legacy = {n: categorize.categorize(parse(n), direction, file_cats) for n in narrations}
    assert {n: classify(db, n, direction) for n in narrations} == legacy
    assert any(k is not None for k, _ in legacy.values())


def test_a_credit_from_a_merchant_is_a_refund(db: sqlite3.Connection) -> None:
    store(db, WITH_REFUND)
    assert classify(db, NARRATIONS["swiggy"].format(n=1), "credit") == ("refund", "rule")
    assert classify(db, NARRATIONS["swiggy"].format(n=1), "debit") == ("food", "rule")


def test_a_rule_that_reads_the_account_sees_the_one_given(db: sqlite3.Connection) -> None:
    store(db, A)
    rs = RuleSet.model_validate({
        "categories": [{"key": "misc", "label": "Misc", "kind": "expense"}],
        "rules": [{"ref": "acct", "priority": 10, "category": "misc",
                   "when": {"op": "equals", "field": "account", "value": 7}}]})
    repo.activate(db, repo.create_draft(db, rs, source="user").id)
    assert classify(db, NARRATIONS["other"].format(n=1), account=7) == ("misc", "rule")
    assert classify(db, NARRATIONS["other"].format(n=1), account=8) == (None, "none")


def test_two_databases_with_different_rules_do_not_share_a_cache(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, A)
    other = connect(str(tmp_path / "other.db"))
    try:
        store(other, B)
        zomato = NARRATIONS["zomato"].format(n=1)
        assert classify(db, zomato) == (None, "none")
        assert classify(other, zomato) == ("food", "rule")
        assert classify(db, zomato) == (None, "none")
    finally:
        other.close()


def test_confirmed_transfers_are_self_transfer_when_the_ruleset_has_it(db: sqlite3.Connection) -> None:
    store(db, A)
    now = active_rules.current(db)
    assert now.confirmed_transfer_category(None) == "self_transfer"
    assert now.confirmed_transfer_category("fund_transfers") == "self_transfer"
    assert now.confirmed_transfer_category("food") == "food"
    store(db, B.replace("  - {key: self_transfer, label: Self transfer, kind: transfer, exclude_from_spend: true}\n", ""))
    assert active_rules.current(db).confirmed_transfer_category(None) is None


# a database with no ruleset


def test_a_new_database_gets_the_default_rules(db: sqlite3.Connection) -> None:
    assert repo.active_info(db) is None
    got = active_rules.categories(db)
    default = categorize.load_categories()
    assert [c.key for c in got.items] == [c.key for c in default.items] and got.refund_key == default.refund_key
    info = repo.active_info(db)
    assert info is not None and info.source == "seed" and info.version == 1


def test_an_erased_database_gets_the_default_rules_again(db: sqlite3.Connection) -> None:
    store(db, A)
    active_rules.current(db)
    erase_all_rows(db)
    assert repo.active_info(db) is None
    assert [c.key for c in active_rules.categories(db).items] == [c.key for c in categorize.load_categories().items]


def test_an_active_ruleset_is_never_replaced_by_the_default(db: sqlite3.Connection) -> None:
    store(db, A)
    active_rules.current(db)
    assert [i.version for i in repo.list_infos(db)] == [1]
    assert [c.key for c in active_rules.categories(db).items] == [c.key for c in cats(A).items]


def test_a_read_only_connection_uses_the_default_rules_and_writes_nothing(tmp_path: Path) -> None:
    path = str(tmp_path / "ro.db")
    connect(path).close()  # a database that has no ruleset yet
    ro = open_read_only(path)
    try:
        got = active_rules.current(ro)
        assert [c.key for c in got.categories.items] == [c.key for c in categorize.load_categories().items]
        assert got.classify(parse(NARRATIONS["swiggy"].format(n=1)), "debit", 1000, 1, "2026-02-03") == (
            categorize.categorize(parse(NARRATIONS["swiggy"].format(n=1)), "debit", categorize.load_categories()))
    finally:
        ro.close()
    check = connect(path)
    try:
        assert repo.list_infos(check) == []  # nothing was stored through the read-only connection
    finally:
        check.close()


def test_a_read_only_connection_uses_the_stored_rules_when_there_are_some(tmp_path: Path) -> None:
    path = str(tmp_path / "ro2.db")
    rw = connect(path)
    store(rw, B)
    rw.close()
    ro = open_read_only(path)
    try:
        assert active_rules.categories(ro).get("transport") is not None
    finally:
        ro.close()


# the services that give rows a category


def test_taking_a_row_back_to_the_rules_uses_the_stored_rules(db: sqlite3.Connection) -> None:
    store(db, B)
    acc = add_account(db)
    t_id = add_txn(db, acc, narration=NARRATIONS["zomato"].format(n=1))
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("shopping", "manual", t_id))
    assert back_to_rules(db, get_transactions(db, [t_id])[t_id], active_rules.current(db))
    assert db.execute('SELECT category_key, category_source FROM "transaction"').fetchone() == ("food", "rule")


def test_a_confirmed_transfer_becomes_self_transfer_under_the_stored_rules(db: sqlite3.Connection) -> None:
    store(db, A)
    acc = add_account(db)
    t_id = add_txn(db, acc, narration=NARRATIONS["other"].format(n=1))
    mark_confirmed_transfer(db, [t_id], active_rules.current(db))
    assert db.execute('SELECT category_key, category_source FROM "transaction"').fetchone() == ("self_transfer", "rule")
