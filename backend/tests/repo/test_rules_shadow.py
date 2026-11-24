"""Shadow mode: the stored ruleset compared with the legacy engine inside recategorize, and never in charge.
All data is invented."""

import json
import logging
import sqlite3
from pathlib import Path

import pytest

from app import config
from app.categorize import Categories, parse_categories
from app.repo import rules as repo
from app.repo.transactions import list_transactions
from app.services import rules_mode, rules_seed
from app.services.categories import recategorize
from tests.repo.conftest import add_account, add_link, add_txn

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "rules_parity"
FROZEN_TEXT = (FIXTURES / "categories.yaml").read_text(encoding="utf-8")
CASES = json.loads((FIXTURES / "corpus.json").read_text(encoding="utf-8"))

CATS = """
categories:
  - {key: food, label: Food, kind: expense, keywords: [swiggy]}
  - {key: shopping, label: Shopping, kind: expense, keywords: [amazon]}
  - {key: salary, label: Salary, kind: income, keywords: [payroll]}
  - {key: fund_transfers, label: Fund transfers, kind: expense, channels: [IMPS]}
  - {key: self_transfer, label: Self transfer, kind: transfer, exclude_from_spend: true}
"""
SWIGGY = "UPI-SWIGGY-SWIGGY@YBL-YESB0YBLUPI-428157026989-ORDER"
AMAZON = "UPI-AMAZON PAY-AMAZONPAY@APL-UTIB0000001-428157026992-ORDER"
OTHER = "UPI-TEST PERSON TWO-PERSON2@OKSBI-SBIN0000001-428157027011-LUNCH"
IMPS_OUT = "IMPS-400000000001-TEST OWNER NAME-TESTBANK-XXXXXXXX0002-TRANSFER"
IMPS_IN = "IMPS-400000000002-TEST OWNER NAME-TESTBANK-XXXXXXXX0001-TRANSFER"


@pytest.fixture
def cats() -> Categories:
    return parse_categories(CATS)


@pytest.fixture
def shadow_on(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    rules_mode.set_mode(db, "shadow")


def store(db: sqlite3.Connection, tmp_path: Path, text: str) -> None:
    p = tmp_path / "stored.yaml"
    p.write_text(text, encoding="utf-8")
    rules_seed.import_categories(db, p)


def three(db: sqlite3.Connection) -> list[int]:
    acc = add_account(db)
    return [add_txn(db, acc, narration=n, date=f"2026-01-0{i + 1}") for i, n in enumerate((SWIGGY, AMAZON, OTHER))]


def table(db: sqlite3.Connection) -> list[tuple[object, ...]]:
    return db.execute('SELECT id, channel, category_key, category_source FROM "transaction" ORDER BY id').fetchall()


# the flag


def test_the_default_is_legacy_and_a_saved_choice_is_kept(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    assert rules_mode.mode(db) == "legacy"
    rules_mode.set_mode(db, "shadow")
    assert rules_mode.mode(db) == "shadow"
    assert db.execute("SELECT value FROM app_setting WHERE key = 'rules_engine'").fetchone() == (1,)
    rules_mode.set_mode(db, "legacy")
    assert rules_mode.mode(db) == "legacy"


def test_the_environment_wins_over_the_saved_choice(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    rules_mode.set_mode(db, "shadow")
    monkeypatch.setattr(config, "RULES_ENGINE", "legacy")
    assert rules_mode.mode(db) == "legacy"


def test_a_number_this_version_does_not_know_means_legacy(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    for value in (-1, 3, 99):
        db.execute("INSERT INTO app_setting (key, value) VALUES ('rules_engine', ?) ON CONFLICT (key) DO UPDATE SET"
                   " value = excluded.value", (value,))
        assert rules_mode.mode(db) == "legacy"


def test_only_a_known_mode_can_be_saved(db: sqlite3.Connection) -> None:
    for bad in ("", "SHADOW", "stored"):
        with pytest.raises(ValueError):
            rules_mode.set_mode(db, bad)
    assert db.execute("SELECT count(*) FROM app_setting WHERE key = 'rules_engine'").fetchone() == (0,)


# legacy mode is untouched


def test_in_legacy_mode_nothing_is_compared_and_the_stored_rules_are_not_read(
        db: sqlite3.Connection, cats: Categories, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "RULES_ENGINE", None)
    three(db)

    def boom(*a: object, **k: object) -> None:
        raise AssertionError("the stored ruleset was read")

    monkeypatch.setattr(repo, "load_active", boom)
    assert recategorize(db, cats).shadow is None


# shadow mode


def test_when_the_stored_rules_are_the_files_nothing_differs(db: sqlite3.Connection, shadow_on: None, tmp_path: Path,
                                                            cats: Categories) -> None:
    store(db, tmp_path, CATS)
    three(db)
    res = recategorize(db, cats)
    assert res.shadow is not None
    assert (res.shadow.status, res.shadow.rows, res.shadow.diverged, res.shadow.in_sync) == ("compared", 3, 0, True)
    assert res.shadow.differing == () and res.shadow.seconds > 0


def test_the_results_are_those_of_the_legacy_engine_whether_or_not_shadow_is_on(
        db: sqlite3.Connection, shadow_on: None, tmp_path: Path, cats: Categories) -> None:
    store(db, tmp_path, CATS)
    three(db)
    recategorize(db, cats)
    with_shadow = table(db)
    rules_mode.set_mode(db, "legacy")
    db.execute('UPDATE "transaction" SET category_key = NULL, category_source = \'none\', channel = NULL')
    res = recategorize(db, cats)
    assert res.shadow is None and table(db) == with_shadow


def test_a_row_the_stored_rules_would_categorise_otherwise_is_counted_and_not_applied(
        db: sqlite3.Connection, shadow_on: None, tmp_path: Path, cats: Categories) -> None:
    store(db, tmp_path, CATS.replace("swiggy", "zomato"))  # the stored rules do not know Swiggy
    three(db)
    res = recategorize(db, cats)
    assert res.shadow is not None
    assert (res.shadow.diverged, res.shadow.in_sync) == (1, False)
    assert res.shadow.differing == (("food", "none", 1),)
    assert [r[2] for r in table(db)] == ["food", "shopping", None]  # still what categories.yaml says


def test_a_row_set_by_hand_is_not_compared(db: sqlite3.Connection, shadow_on: None, tmp_path: Path,
                                           cats: Categories) -> None:
    store(db, tmp_path, CATS.replace("swiggy", "zomato"))
    ids = three(db)
    db.execute("UPDATE \"transaction\" SET category_key = 'shopping', category_source = 'manual' WHERE id = ?", (ids[0],))
    res = recategorize(db, cats)
    assert res.shadow is not None and (res.shadow.rows, res.shadow.diverged) == (2, 0)


def test_the_log_has_counts_and_category_keys_and_nothing_a_row_says(
        db: sqlite3.Connection, shadow_on: None, tmp_path: Path, cats: Categories, caplog: pytest.LogCaptureFixture) -> None:
    store(db, tmp_path, CATS.replace("swiggy", "zomato"))
    three(db)
    with caplog.at_level(logging.INFO, logger="app.services.rules_shadow"):
        recategorize(db, cats)
    text = " ".join(r.getMessage() for r in caplog.records)
    assert "3 rows compared, 1 differ" in text and "food->none: 1" in text and "run app.tools.rules_import" in text
    assert all(w not in text.upper() for w in ("SWIGGY", "AMAZON", "PERSON2", "428157"))


def test_a_clean_comparison_is_logged_as_information(
        db: sqlite3.Connection, shadow_on: None, tmp_path: Path, cats: Categories, caplog: pytest.LogCaptureFixture) -> None:
    store(db, tmp_path, CATS)
    three(db)
    with caplog.at_level(logging.INFO, logger="app.services.rules_shadow"):
        recategorize(db, cats)
    assert [(r.levelno, r.getMessage().split(";")[0]) for r in caplog.records] == [
        (logging.INFO, "rules shadow: 3 rows compared, 0 differ")]


def test_with_no_ruleset_stored_the_run_is_as_it_was_and_says_so(
        db: sqlite3.Connection, shadow_on: None, cats: Categories) -> None:
    three(db)
    res = recategorize(db, cats)
    assert res.shadow is not None and res.shadow.status == "no_ruleset"
    assert [r[2] for r in table(db)] == ["food", "shopping", None]


def test_a_stored_ruleset_that_cannot_be_used_does_not_stop_the_run(
        db: sqlite3.Connection, shadow_on: None, tmp_path: Path, cats: Categories, monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture) -> None:
    store(db, tmp_path, CATS)
    three(db)

    def boom(*a: object, **k: object) -> None:
        raise RuntimeError("broken")

    monkeypatch.setattr(repo, "load_active", boom)
    res = recategorize(db, cats)
    assert res.shadow is not None and res.shadow.status == "failed"
    assert [r[2] for r in table(db)] == ["food", "shopping", None] and res.changed == 3
    assert "could not be loaded" in caplog.text


def test_a_row_that_cannot_be_compared_stops_the_comparison_and_not_the_run(
        db: sqlite3.Connection, shadow_on: None, tmp_path: Path, cats: Categories, monkeypatch: pytest.MonkeyPatch) -> None:
    store(db, tmp_path, CATS)
    three(db)
    from app.services import rules_shadow

    def boom(*a: object, **k: object) -> None:
        raise ValueError("bad row")

    monkeypatch.setattr(rules_shadow, "build_facts", boom)
    res = recategorize(db, cats)
    assert res.shadow is not None and res.shadow.status == "failed"
    assert [r[2] for r in table(db)] == ["food", "shopping", None]


def test_it_writes_nothing_to_the_rules_tables_or_the_rows(db: sqlite3.Connection, shadow_on: None, tmp_path: Path,
                                                           cats: Categories) -> None:
    store(db, tmp_path, CATS.replace("swiggy", "zomato"))
    three(db)
    before = [db.execute(f"SELECT * FROM {t}").fetchall() for t in ("ruleset", "ruleset_rule", "rule_run", "rule_run_change")]
    recategorize(db, cats)
    after = [db.execute(f"SELECT * FROM {t}").fetchall() for t in ("ruleset", "ruleset_rule", "rule_run", "rule_run_change")]
    assert before == after


def test_a_confirmed_transfer_leg_is_compared_as_self_transfer(db: sqlite3.Connection, shadow_on: None, tmp_path: Path,
                                                               cats: Categories) -> None:
    store(db, tmp_path, CATS)
    a, b = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    debit = add_txn(db, a, "debit", narration=IMPS_OUT)
    credit = add_txn(db, b, "credit", narration=IMPS_IN)
    add_link(db, a, b, 10000, debit, credit, "confirmed")
    res = recategorize(db, cats)
    assert res.shadow is not None and (res.shadow.rows, res.shadow.diverged) == (2, 0)
    assert {t.category_key for t in list_transactions(db)} == {"self_transfer"}


def test_the_recorded_corpus_shows_no_difference_through_the_stored_rules(
        db: sqlite3.Connection, shadow_on: None, tmp_path: Path) -> None:
    store(db, tmp_path, FROZEN_TEXT)
    acc = add_account(db)
    for i, case in enumerate(CASES):
        add_txn(db, acc, str(case["direction"]), narration=str(case["text"]), date="2026-01-05", balance=i)
    res = recategorize(db, parse_categories(FROZEN_TEXT))
    assert res.shadow is not None
    assert (res.shadow.rows, res.shadow.diverged, res.shadow.in_sync) == (len(CASES), 0, True)
    for t, case in zip(sorted(list_transactions(db), key=lambda t: t.balance_paise or 0), CASES):
        assert (t.category_key, t.category_source) == (case["key"], case["source"])
