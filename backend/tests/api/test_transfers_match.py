"""The transfer matcher as a service and as an import/undo hook (task 8.1). Invented data."""

import logging
import sqlite3
from pathlib import Path

import pytest

from app import config
from app.repo import parties, transactions
from app.repo import transfers as repo
from app.services import imports, preview, undo
from app.services import transfers as service
from tests.api.test_commit_service import go
from tests.api.test_preview_service import make_account, run
from tests.repo.conftest import add_account, add_import, add_link, add_txn, attach, count

OWN = "IMPS-400000000001-TEST OWNER NAME-TESTBANK-XXXXXXXX0002-TRANSFER"
STRANGER = "IMPS-400000000002-SOMEONE ELSE-TESTBANK-XXXXXXXX0003-TRANSFER"
SWEEP = "SWEEP TFR DR   00000001 TO 00001 TESTBR"


def confirm_own_name(db: sqlite3.Connection, name: str = "Test Owner Name") -> None:
    parties.add_alias(db, parties.get_self_party(db).id, "name", name, "manual")


def two(db: sqlite3.Connection) -> tuple[int, int]:
    return add_account(db), add_account(db, "current", "Test Current", "indian_bank")


def statuses(db: sqlite3.Connection) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in db.execute("SELECT status, source FROM transfer_link ORDER BY id")]


# --- suggesting ---

def test_nothing_is_suggested_before_the_user_confirms_their_name(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    add_txn(db, sav, "debit", 250000, "2026-03-10", narration=OWN)
    add_txn(db, cur, "credit", 250000, "2026-03-10", narration=STRANGER)
    assert service.run_matcher(db) == service.MatchResult(0, 0) and count(db, "transfer_link") == 0


def test_a_pair_with_a_confirmed_own_name_is_suggested_and_never_confirmed(db: sqlite3.Connection) -> None:
    confirm_own_name(db)
    sav, cur = two(db)
    d = add_txn(db, sav, "debit", 250000, "2026-03-10", narration=OWN)
    c = add_txn(db, cur, "credit", 250000, "2026-03-11", narration=STRANGER)
    assert service.run_matcher(db) == service.MatchResult(1, 0)
    (link,) = repo.list_links(db, "suggested", 10, 0)[0]
    assert (link.debit_txn_id, link.credit_txn_id, link.amount_paise) == (d, c, 250000)
    assert (link.debit_account_id, link.credit_account_id) == (sav, cur)
    assert link.status == "suggested" and link.source == "matcher" and link.decided_at is None
    assert link.score is not None and 0 < link.score <= 100


def test_a_rerun_adds_no_duplicate(db: sqlite3.Connection) -> None:
    confirm_own_name(db)
    sav, cur = two(db)
    add_txn(db, sav, "debit", 250000, "2026-03-10", narration=OWN)
    add_txn(db, cur, "credit", 250000, "2026-03-10", narration=STRANGER)
    service.run_matcher(db)
    assert service.run_matcher(db) == service.MatchResult(0, 0) and count(db, "transfer_link") == 1


def test_no_matcher_run_ever_confirms(db: sqlite3.Connection) -> None:
    confirm_own_name(db)
    sav, cur = two(db)
    for day in ("2026-03-10", "2026-03-20", "2026-03-30"):
        add_txn(db, sav, "debit", 250000, day, narration=OWN)
        add_txn(db, cur, "credit", 250000, day, narration=STRANGER)
    service.run_matcher(db)
    service.run_matcher(db)
    assert {s for s, _ in statuses(db)} == {"suggested"} and count(db, "transfer_link") == 3


def test_a_confirmed_pair_is_not_taken_over_by_a_new_candidate(db: sqlite3.Connection) -> None:
    confirm_own_name(db)
    sav, cur = two(db)
    d = add_txn(db, sav, "debit", 250000, "2026-03-10", narration=OWN)
    c = add_txn(db, cur, "credit", 250000, "2026-03-12", narration=STRANGER)
    add_link(db, sav, cur, 250000, d, c, "confirmed")
    add_txn(db, cur, "credit", 250000, "2026-03-10", narration=STRANGER)  # closer in date, but d is taken
    assert service.run_matcher(db) == service.MatchResult(0, 0) and count(db, "transfer_link") == 1


def test_a_rejected_pair_is_not_suggested_again(db: sqlite3.Connection) -> None:
    confirm_own_name(db)
    sav, cur = two(db)
    d = add_txn(db, sav, "debit", 250000, "2026-03-10", narration=OWN)
    c = add_txn(db, cur, "credit", 250000, "2026-03-10", narration=STRANGER)
    add_link(db, sav, cur, 250000, d, c, "rejected")
    assert service.run_matcher(db) == service.MatchResult(0, 0) and statuses(db) == [("rejected", "matcher")]


def test_a_rejected_pair_does_not_block_another_partner(db: sqlite3.Connection) -> None:
    confirm_own_name(db)
    sav, cur = two(db)
    d = add_txn(db, sav, "debit", 250000, "2026-03-10", narration=OWN)
    c = add_txn(db, cur, "credit", 250000, "2026-03-10", narration=STRANGER)
    add_link(db, sav, cur, 250000, d, c, "rejected")
    c2 = add_txn(db, cur, "credit", 250000, "2026-03-11", narration=STRANGER)
    assert service.run_matcher(db) == service.MatchResult(1, 0)
    assert repo.live_links(db, [d]) and repo.live_links(db, [c2])


def test_a_confirmed_name_on_a_second_account_is_used_too(db: sqlite3.Connection) -> None:
    """The name alias belongs to the user, not to one account."""
    confirm_own_name(db)
    _, cur = two(db)
    third = add_account(db, "savings", "Test Third", "sbi")
    add_txn(db, third, "debit", 90000, "2026-04-01", narration=OWN)
    add_txn(db, cur, "credit", 90000, "2026-04-02", narration=STRANGER)
    assert service.run_matcher(db).suggested == 1


def test_cash_rows_are_left_alone(db: sqlite3.Connection) -> None:
    confirm_own_name(db)
    sav, cur = two(db)
    add_txn(db, sav, "debit", 250000, "2026-03-10", narration="ATM WDL TEST OWNER NAME")
    add_txn(db, cur, "credit", 250000, "2026-03-10", narration="CSH DEP (CDM) TEST OWNER NAME")
    assert service.run_matcher(db) == service.MatchResult(0, 0)


# --- the SBI sweep ---

def sbi(db: sqlite3.Connection) -> tuple[int, int]:
    sav = add_account(db, "savings", "Test SBI Savings", "sbi")
    return sav, add_account(db, "deposit", "Test SBI MOD", "sbi", parent=sav)


def test_a_sweep_debit_is_suggested_against_the_deposit(db: sqlite3.Connection) -> None:
    sav, mod = sbi(db)
    t = add_txn(db, sav, "debit", 15_500_000, "2026-09-17", narration=SWEEP)
    assert service.run_matcher(db) == service.MatchResult(0, 1)
    (link,) = repo.list_links(db, "suggested", 10, 0)[0]
    assert (link.debit_txn_id, link.credit_txn_id, link.credit_account_id, link.debit_account_id) == (t, None, mod, sav)
    assert link.status == "suggested" and link.source == "matcher" and link.amount_paise == 15_500_000
    assert service.run_matcher(db) == service.MatchResult(0, 0)  # and not twice


def test_a_sweep_needs_exactly_one_deposit(db: sqlite3.Connection) -> None:
    sav = add_account(db, "savings", "Test SBI Savings", "sbi")
    add_txn(db, sav, "debit", 500000, "2026-09-17", narration=SWEEP)
    assert service.run_matcher(db) == service.MatchResult(0, 0)  # none
    add_account(db, "deposit", "Test MOD One", "sbi", parent=sav)
    add_account(db, "deposit", "Test MOD Two", "sbi", parent=sav)
    assert service.run_matcher(db) == service.MatchResult(0, 0)  # two: which one is not known


def test_dep_tfr_is_not_deposit_money(db: sqlite3.Connection) -> None:
    sav, _ = sbi(db)
    add_txn(db, sav, "credit", 500000, "2026-09-17", narration="DEP TFR UPI/CR/400000000006/SOMEONE ELSE")
    add_txn(db, sav, "debit", 500000, "2026-09-18", narration="WDL TFR UPI/DR/400000000007/SOMEONE ELSE")
    assert service.run_matcher(db) == service.MatchResult(0, 0)


def test_a_rejected_sweep_is_not_suggested_again(db: sqlite3.Connection) -> None:
    sav, mod = sbi(db)
    t = add_txn(db, sav, "debit", 500000, "2026-09-17", narration=SWEEP)
    add_link(db, sav, mod, 500000, t, None, "rejected")
    assert service.run_matcher(db) == service.MatchResult(0, 0)


def test_a_sweep_on_a_non_sbi_account_with_no_deposit_is_ignored(db: sqlite3.Connection) -> None:
    sav, _ = two(db)
    add_txn(db, sav, "debit", 500000, "2026-09-17", narration=SWEEP)
    assert service.run_matcher(db) == service.MatchResult(0, 0)


# --- cash: ATM withdrawals and cash deposits against the cash account ---

ATM = "ATM WDL 400000000001 TESTBR"
CDM = "CSH DEP (CDM) 400000000002 TESTBR"
COUNTER = "CASH DEP 400000000003 TESTBR"


def with_cash(db: sqlite3.Connection) -> tuple[int, int]:
    return add_account(db), add_account(db, "cash", "Test Cash", None)


def test_an_atm_withdrawal_is_suggested_against_the_cash_account(db: sqlite3.Connection) -> None:
    sav, cash = with_cash(db)
    t = add_txn(db, sav, "debit", 500000, "2026-03-10", narration=ATM)
    assert service.run_matcher(db) == service.MatchResult(0, 0, 1)
    (link,) = repo.list_links(db, "suggested", 10, 0)[0]
    assert (link.debit_account_id, link.debit_txn_id, link.credit_account_id, link.credit_txn_id) == (sav, t, cash, None)
    assert link.status == "suggested" and link.source == "matcher" and link.decided_at is None
    assert link.amount_paise == 500000 and link.score is not None and 0 < link.score <= 100


def test_a_cdm_deposit_is_suggested_from_the_cash_account(db: sqlite3.Connection) -> None:
    sav, cash = with_cash(db)
    t = add_txn(db, sav, "credit", 750000, "2026-03-11", narration=CDM)
    assert service.run_matcher(db) == service.MatchResult(0, 0, 1)
    (link,) = repo.list_links(db, "suggested", 10, 0)[0]
    assert (link.debit_account_id, link.debit_txn_id, link.credit_account_id, link.credit_txn_id) == (cash, None, sav, t)
    assert link.status == "suggested" and link.amount_paise == 750000


def test_a_counter_cash_deposit_is_suggested_too(db: sqlite3.Connection) -> None:
    sav, cash = with_cash(db)
    t = add_txn(db, sav, "credit", 20000, "2026-03-11", narration=COUNTER)
    assert service.run_matcher(db).cash == 1
    (link,) = repo.list_links(db, "suggested", 10, 0)[0]
    assert (link.debit_account_id, link.credit_txn_id) == (cash, t)


def test_a_cash_rerun_adds_nothing_and_nothing_is_confirmed(db: sqlite3.Connection) -> None:
    sav, _ = with_cash(db)
    add_txn(db, sav, "debit", 500000, "2026-03-10", narration=ATM)
    add_txn(db, sav, "credit", 750000, "2026-03-11", narration=CDM)
    assert service.run_matcher(db).cash == 2
    assert service.run_matcher(db) == service.MatchResult(0, 0, 0)
    assert statuses(db) == [("suggested", "matcher")] * 2


def test_cash_needs_exactly_one_cash_account(db: sqlite3.Connection) -> None:
    sav = add_account(db)
    add_txn(db, sav, "debit", 500000, "2026-03-10", narration=ATM)
    add_txn(db, sav, "credit", 750000, "2026-03-11", narration=CDM)
    assert service.run_matcher(db) == service.MatchResult(0, 0, 0)  # none
    add_account(db, "cash", "Test Cash One", None)
    add_account(db, "cash", "Test Cash Two", None)
    assert service.run_matcher(db) == service.MatchResult(0, 0, 0)  # two: which one is not known
    assert count(db, "transfer_link") == 0


def test_only_atm_and_cash_deposit_rows_are_cash(db: sqlite3.Connection) -> None:
    sav, _ = with_cash(db)
    add_txn(db, sav, "debit", 1200, "2026-03-10", narration="POS 400000000004 TEST SHOP")
    add_txn(db, sav, "debit", 1300, "2026-03-10", narration="UPI/DR/400000000005/SOMEONE ELSE/TESTBANK")
    add_txn(db, sav, "credit", 1400, "2026-03-10", narration="ATM REVERSAL 400000000006")
    add_txn(db, sav, "debit", 1500, "2026-03-10", narration="ATMCard AMC 2026")  # a card fee, not a withdrawal
    assert service.run_matcher(db) == service.MatchResult(0, 0, 0)


def test_a_card_account_is_left_alone(db: sqlite3.Connection) -> None:
    """A card cash advance is borrowing, not the user's own money moving."""
    card = add_account(db, "credit_card", "Test Card", "hdfc")
    add_account(db, "cash", "Test Cash", None)
    add_txn(db, card, "debit", 500000, "2026-03-10", narration=ATM)
    assert service.run_matcher(db) == service.MatchResult(0, 0, 0)


def test_a_current_account_counts_as_a_bank_account(db: sqlite3.Connection) -> None:
    _, cur = two(db)
    add_account(db, "cash", "Test Cash", None)
    add_txn(db, cur, "debit", 500000, "2026-03-10", narration=ATM)
    assert service.run_matcher(db).cash == 1


def test_a_rejected_cash_link_is_not_suggested_again(db: sqlite3.Connection) -> None:
    sav, cash = with_cash(db)
    out = add_txn(db, sav, "debit", 500000, "2026-03-10", narration=ATM)
    inn = add_txn(db, sav, "credit", 750000, "2026-03-11", narration=CDM)
    add_link(db, sav, cash, 500000, out, None, "rejected")
    add_link(db, cash, sav, 750000, None, inn, "rejected")
    assert service.run_matcher(db) == service.MatchResult(0, 0, 0)
    assert {s for s, _ in statuses(db)} == {"rejected"}


def test_a_confirmed_cash_link_keeps_its_row(db: sqlite3.Connection) -> None:
    sav, cash = with_cash(db)
    t = add_txn(db, sav, "debit", 500000, "2026-03-10", narration=ATM)
    add_link(db, sav, cash, 500000, t, None, "confirmed")
    assert service.run_matcher(db) == service.MatchResult(0, 0, 0)
    assert statuses(db) == [("confirmed", "matcher")]


def test_a_rejected_withdrawal_does_not_block_another(db: sqlite3.Connection) -> None:
    sav, cash = with_cash(db)
    first = add_txn(db, sav, "debit", 500000, "2026-03-10", narration=ATM)
    add_link(db, sav, cash, 500000, first, None, "rejected")
    second = add_txn(db, sav, "debit", 500000, "2026-03-12", narration=ATM)
    assert service.run_matcher(db).cash == 1
    assert repo.live_links(db, [second]) and not repo.live_links(db, [first])


def test_a_cash_link_explains_itself_on_both_sides(db: sqlite3.Connection) -> None:
    sav, cash = with_cash(db)
    out = add_txn(db, sav, "debit", 500000, "2026-03-10", narration=ATM)
    inn = add_txn(db, sav, "credit", 750000, "2026-03-11", narration=CDM)
    service.run_matcher(db)
    links = {v.link.debit_txn_id or v.link.credit_txn_id: v for v in service.list_links(db, "suggested", 10, 0).items}
    out_view, in_view = links[out], links[inn]
    assert [r.code for r in out_view.reasons] == ["cash"] and [r.code for r in in_view.reasons] == ["cash"]
    assert out_view.credit.txn is None and out_view.credit.account_name == "Test Cash"
    assert in_view.debit.txn is None and in_view.debit.account_id == cash


def test_a_cash_account_does_not_change_a_pair_or_sweep(db: sqlite3.Connection) -> None:
    confirm_own_name(db)
    sav, cur = two(db)
    add_account(db, "cash", "Test Cash", None)
    add_txn(db, sav, "debit", 250000, "2026-03-10", narration=OWN)
    add_txn(db, cur, "credit", 250000, "2026-03-10", narration=STRANGER)
    assert service.run_matcher(db) == service.MatchResult(1, 0, 0)


# --- the import and undo hooks ---

@pytest.fixture
def hooked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    preview.forget_all()
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    monkeypatch.setattr(imports, "POST_IMPORT_HOOKS", [service.after_import])
    monkeypatch.setattr(imports, "POST_UNDO_HOOKS", [service.after_undo])


def test_the_matcher_registers_itself_for_both_hooks() -> None:
    assert service.after_import in imports.POST_IMPORT_HOOKS and service.after_undo in imports.POST_UNDO_HOOKS


def test_an_import_runs_the_matcher_and_suggests_the_sweep(db: sqlite3.Connection, fx: dict[str, bytes], hooked: None) -> None:
    savings = make_account(db, bank="SBI", number="XXXXXXX0001")
    r = go(db, run(db, fx, "sbi_statement.xlsx").token, account_id=savings)
    assert r.deposit_account_id is not None
    (link,) = repo.list_links(db, "suggested", 10, 0)[0]
    assert (link.credit_account_id, link.credit_txn_id, link.amount_paise) == (r.deposit_account_id, None, 15_500_000)
    t = transactions.get_transaction(db, link.debit_txn_id or 0)
    assert t is not None and t.narration.startswith("SWEEP TFR DR")


def test_undoing_the_import_removes_the_suggestion_and_rematches_the_freed_row(db: sqlite3.Connection, hooked: None) -> None:
    confirm_own_name(db)
    sav, cur = two(db)
    third = add_account(db, "savings", "Test Third", "sbi")
    d = add_txn(db, sav, "debit", 250000, "2026-03-10", narration=OWN)
    c_cur = add_txn(db, cur, "credit", 250000, "2026-03-10", narration=STRANGER)
    c_third = add_txn(db, third, "credit", 250000, "2026-03-12", narration=STRANGER)
    imp_cur, imp_other = add_import(db, cur), add_import(db, sav)
    attach(db, imp_cur, c_cur)
    attach(db, imp_other, d)
    attach(db, imp_other, c_third)
    service.run_matcher(db)
    assert repo.live_links(db, [d]) and repo.live_links(db, [c_cur])  # d pairs with the closer credit
    undo.undo(db, imp_cur)
    assert transactions.get_transaction(db, c_cur) is None
    (link,) = repo.list_links(db, "suggested", 10, 0)[0]
    assert (link.debit_txn_id, link.credit_txn_id) == (d, c_third)  # d was freed and found its other partner


def test_a_failing_matcher_does_not_fail_the_import(db: sqlite3.Connection, fx: dict[str, bytes], hooked: None,
                                                    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    def boom(conn: sqlite3.Connection) -> service.MatchResult:
        raise RuntimeError("matcher broke")

    monkeypatch.setattr(service, "run_matcher", boom)
    with caplog.at_level(logging.ERROR):
        r = go(db, run(db, fx, "hdfc_statement.xlsx").token, account_id=make_account(db))
    assert r.rows_new > 0 and count(db, "transaction") == r.rows_new
    assert any("matcher" in rec.getMessage().lower() for rec in caplog.records)
