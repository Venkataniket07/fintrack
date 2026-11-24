"""services.active_rules: which categories and which rules are in force, by the engine mode. All data is invented."""

import logging
import sqlite3
from pathlib import Path

import pytest

from app import categorize, config
from app.narration import parse
from app.repo import rules as repo
from app.repo.db import connect
from app.repo.transactions import get_transactions
from app.rules.ruleset import RuleSet
from app.services import active_rules, rules_mode, rules_seed
from app.services import rules as svc
from app.services.categories import back_to_rules, mark_confirmed_transfer
from tests.repo.conftest import add_account, add_txn
from tests.repo.rules_support import A, B, NARRATIONS, cats

WITH_REFUND = A.replace("categories:\n", "refund_category: refund\ncategories:\n") + (
    "  - {key: refund, label: Refund, kind: income, keywords: [refund]}\n")
NO_FOOD = "\n".join(line for line in A.splitlines() if "key: food" not in line)


@pytest.fixture(autouse=True)
def legacy_file_is_a(monkeypatch: pytest.MonkeyPatch) -> None:
    """The categories in force from the file are A, and the engine is not chosen by the environment."""
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    monkeypatch.setattr(categorize, "_active", cats(A))
    monkeypatch.setattr(categorize, "_problem", None)


def store(db: sqlite3.Connection, tmp_path: Path, text: str, name: str = "c.yaml") -> None:
    """The ruleset for `text` as the active one."""
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    rules_seed.import_categories(db, p, activate=True)


def classify(db: sqlite3.Connection, narration: str, direction: str = "debit", account: int = 1) -> tuple[str | None, str]:
    return active_rules.current(db).classify(parse(narration), direction, 1000, account, "2026-02-03")


# legacy and shadow read the file


def test_in_legacy_mode_the_categories_are_the_files(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, B)  # a stored ruleset that differs from the file is not read
    assert [c.key for c in active_rules.categories(db).items] == [c.key for c in cats(A).items]
    assert classify(db, NARRATIONS["zomato"].format(n=1)) == (None, "none")


def test_shadow_mode_still_reads_the_file(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, B)
    rules_mode.set_mode(db, "shadow")
    assert active_rules.categories(db) is categorize.active_categories()


# db reads the stored ruleset


def test_in_db_mode_the_categories_are_the_active_rulesets(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, A)
    rules_mode.set_mode(db, "db")
    got = active_rules.categories(db)
    assert [(c.key, c.label, c.kind, c.exclude_from_spend) for c in got.items] == [
        (c.key, c.label, c.kind, c.exclude_from_spend) for c in cats(A).items]
    assert all(c.keywords == () and c.channels == () for c in got.items)


def test_a_new_active_ruleset_is_in_force_with_no_reload(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, A)
    rules_mode.set_mode(db, "db")
    assert classify(db, NARRATIONS["uber"].format(n=1)) == (None, "none")
    store(db, tmp_path, B, "b.yaml")
    assert classify(db, NARRATIONS["uber"].format(n=1)) == ("transport", "rule")
    assert active_rules.categories(db).get("transport") is not None


def test_the_refund_category_comes_from_the_ruleset(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, WITH_REFUND)
    rules_mode.set_mode(db, "db")
    assert active_rules.categories(db).refund_key == "refund"


@pytest.mark.parametrize("text", [A, WITH_REFUND])
@pytest.mark.parametrize("direction", ["debit", "credit"])
def test_the_stored_rules_give_what_the_file_gives(db: sqlite3.Connection, tmp_path: Path, text: str, direction: str) -> None:
    file_cats = cats(text)
    store(db, tmp_path, text)
    narrations = [n.format(n=1) for n in NARRATIONS.values()] + [
        "UPI-SWIGGY REFUND-SWIGGY@YBL-YESB0YBLUPI-428157099999-REFUND", "IMPS-428100000001-TEST PERSON-HDFC-NOTE",
        "PAYROLL TEST CO JAN", "NEFT-TEST CO-PAYROLL-JAN"]
    legacy = {n: active_rules.of(file_cats).classify(parse(n), direction, 1000, 1, "2026-02-03") for n in narrations}
    rules_mode.set_mode(db, "db")
    assert {n: classify(db, n, direction) for n in narrations} == legacy
    assert any(k is not None for k, _ in legacy.values())


def test_a_credit_from_a_merchant_is_a_refund_in_db_mode(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, WITH_REFUND)
    rules_mode.set_mode(db, "db")
    assert classify(db, NARRATIONS["swiggy"].format(n=1), "credit") == ("refund", "rule")
    assert classify(db, NARRATIONS["swiggy"].format(n=1), "debit") == ("food", "rule")


def test_a_rule_that_reads_the_account_sees_the_one_given(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, A)
    rs = RuleSet.model_validate({
        "categories": [{"key": "misc", "label": "Misc", "kind": "expense"}],
        "rules": [{"ref": "acct", "priority": 10, "category": "misc",
                   "when": {"op": "equals", "field": "account", "value": 7}}]})
    repo.activate(db, repo.create_draft(db, rs, source="user").id)
    rules_mode.set_mode(db, "db")
    assert classify(db, NARRATIONS["other"].format(n=1), account=7) == ("misc", "rule")
    assert classify(db, NARRATIONS["other"].format(n=1), account=8) == (None, "none")


def test_two_databases_with_different_rules_do_not_share_a_cache(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, A)
    rules_mode.set_mode(db, "db")
    other = connect(str(tmp_path / "other.db"))
    try:
        store(other, tmp_path, B, "b.yaml")
        rules_mode.set_mode(other, "db")
        zomato = NARRATIONS["zomato"].format(n=1)
        assert classify(db, zomato) == (None, "none")
        assert classify(other, zomato) == ("food", "rule")
        assert classify(db, zomato) == (None, "none")
    finally:
        other.close()


def test_confirmed_transfers_are_self_transfer_when_the_ruleset_has_it(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, A)
    rules_mode.set_mode(db, "db")
    now = active_rules.current(db)
    assert now.confirmed_transfer_category(None) == "self_transfer"
    assert now.confirmed_transfer_category("fund_transfers") == "self_transfer"
    assert now.confirmed_transfer_category("food") == "food"
    store(db, tmp_path, B.replace("  - {key: self_transfer, label: Self transfer, kind: transfer, exclude_from_spend: true}\n", ""),
          "no_self.yaml")
    assert active_rules.current(db).confirmed_transfer_category(None) is None


# the mode itself


def test_db_cannot_be_chosen_with_no_ruleset(db: sqlite3.Connection) -> None:
    with pytest.raises(ValueError, match="rules_import"):
        rules_mode.set_mode(db, "db")
    assert rules_mode.mode(db) == "legacy"


def test_db_is_saved_and_the_environment_still_wins(db: sqlite3.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store(db, tmp_path, A)
    rules_mode.set_mode(db, "db")
    assert rules_mode.mode(db) == "db"
    monkeypatch.setattr(config, "RULES_ENGINE", "legacy")
    assert rules_mode.mode(db) == "legacy"


def test_db_with_no_ruleset_runs_the_file_and_says_so(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch,
                                                      caplog: pytest.LogCaptureFixture) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", "db")
    monkeypatch.setattr(active_rules, "_said", False)
    with caplog.at_level(logging.ERROR):
        got = active_rules.categories(db)
        active_rules.categories(db)
    assert got is categorize.active_categories()
    assert [r.levelname for r in caplog.records].count("ERROR") == 1  # said once, not on every call
    assert "no active ruleset" in caplog.text


def test_apply_follows_the_mode(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, A)
    assert not svc.apply_enabled(db) and not svc.status(db).apply_enabled
    rules_mode.set_mode(db, "shadow")
    assert not svc.apply_enabled(db)
    rules_mode.set_mode(db, "db")
    assert svc.apply_enabled(db) and svc.status(db).apply_enabled
    svc.require_apply_enabled(db)
    rules_mode.set_mode(db, "legacy")
    with pytest.raises(svc.RuleError) as e:
        svc.require_apply_enabled(db)
    assert e.value.code == "apply_not_enabled"


# the services that give rows a category after the rules run once


def test_taking_a_row_back_to_the_rules_uses_the_stored_rules(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, B)  # the file says A: zomato is not a category there
    rules_mode.set_mode(db, "db")
    acc = add_account(db)
    t_id = add_txn(db, acc, narration=NARRATIONS["zomato"].format(n=1))
    db.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("shopping", "manual", t_id))
    assert back_to_rules(db, get_transactions(db, [t_id])[t_id], active_rules.current(db))
    assert db.execute('SELECT category_key, category_source FROM "transaction"').fetchone() == ("food", "rule")


def test_a_confirmed_transfer_becomes_self_transfer_under_the_stored_rules(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, A)
    rules_mode.set_mode(db, "db")
    acc = add_account(db)
    t_id = add_txn(db, acc, narration=NARRATIONS["other"].format(n=1))
    mark_confirmed_transfer(db, [t_id], active_rules.current(db))
    assert db.execute('SELECT category_key, category_source FROM "transaction"').fetchone() == ("self_transfer", "rule")


def test_a_ruleset_without_a_category_is_not_in_force(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, tmp_path, A)
    rules_mode.set_mode(db, "db")
    assert active_rules.categories(db).get("food") is not None
    store(db, tmp_path, NO_FOOD, "nofood.yaml")
    assert active_rules.categories(db).get("food") is None
