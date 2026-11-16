"""repo/transfers.py `matchable_rows`: the free rows the matcher can do anything with. Invented data."""

import sqlite3

from app.repo import transfers as repo
from tests.repo.conftest import add_account, add_link, add_txn

SWEEP = "SWEEP TFR DR   00000001 TO 00001 TESTBR"


def ids(db: sqlite3.Connection, cash: bool = False) -> set[int]:
    return {f.txn.id for f in repo.matchable_rows(db, cash=cash)}


def two(db: sqlite3.Connection) -> tuple[int, int]:
    return add_account(db), add_account(db, "current", "Test Current", "indian_bank")


def test_a_debit_and_a_credit_of_one_amount_in_two_accounts_are_both_wanted(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    d = add_txn(db, sav, "debit", 50000, "2026-03-10")
    c = add_txn(db, cur, "credit", 50000, "2026-03-10")
    alone = add_txn(db, sav, "debit", 777, "2026-03-10")
    assert ids(db) == {d, c} and alone not in ids(db)


def test_the_window_is_three_days_either_way(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    d = add_txn(db, sav, "debit", 50000, "2026-03-10")
    near = add_txn(db, cur, "credit", 50000, "2026-03-13")
    assert ids(db) == {d, near}
    far = add_txn(db, cur, "credit", 60000, "2026-03-14")
    other = add_txn(db, sav, "debit", 60000, "2026-03-10")
    assert far not in ids(db) and other not in ids(db)
    month_end = add_txn(db, sav, "debit", 70000, "2026-02-27")
    next_month = add_txn(db, cur, "credit", 70000, "2026-03-02")  # three days across a month end
    assert {month_end, next_month} <= ids(db)


def test_the_same_account_the_same_direction_or_another_amount_never_pairs(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    a = add_txn(db, sav, "debit", 50000, "2026-03-10")
    b = add_txn(db, sav, "credit", 50000, "2026-03-10")  # a's account: not a partner for a
    c = add_txn(db, cur, "debit", 50000, "2026-03-10")  # a's direction: not a partner for a, but b's partner
    assert ids(db) == {b, c} and a not in ids(db)
    d = add_txn(db, cur, "credit", 50001, "2026-03-10")  # one paisa off
    assert d not in ids(db)


def test_a_row_whose_only_partner_is_in_a_live_link_is_not_wanted(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    d = add_txn(db, sav, "debit", 50000, "2026-03-10")
    c = add_txn(db, cur, "credit", 50000, "2026-03-10")
    lone = add_txn(db, sav, "debit", 50000, "2026-03-11")  # its partner is c, which the link below holds
    link = add_link(db, sav, cur, 50000, d, c, "suggested")
    assert ids(db) == set() and lone not in ids(db)
    db.execute("UPDATE transfer_link SET status = 'rejected', decided_at = ? WHERE id = ?",  # it holds nothing
               ("2026-03-12T00:00:00+00:00", link))
    assert ids(db) == {d, c, lone}


def test_a_sweep_debit_is_wanted_without_a_partner_and_another_lone_debit_is_not(db: sqlite3.Connection) -> None:
    sav, _ = two(db)
    sweep = add_txn(db, sav, "debit", 900000, "2026-03-10", narration=SWEEP)
    lone = add_txn(db, sav, "debit", 900001, "2026-03-10")
    assert ids(db) == {sweep} and lone not in ids(db)


def test_cash_rows_are_wanted_only_when_the_caller_has_a_cash_account_to_match_them_to(db: sqlite3.Connection) -> None:
    sav, _ = two(db)
    card = add_account(db, "credit_card", "Test Card", "hdfc")
    channels = {"ATM": True, "CDM": True, "CASH": True, "UPI": False}
    wanted: dict[str, int] = {}
    for n, channel in enumerate(channels):
        t = add_txn(db, sav, "debit", 1000 + n, "2026-03-10")
        db.execute('UPDATE "transaction" SET channel = ? WHERE id = ?', (channel, t))
        wanted[channel] = t
    on_card = add_txn(db, card, "debit", 2000, "2026-03-10")
    db.execute('UPDATE "transaction" SET channel = \'ATM\' WHERE id = ?', (on_card,))
    assert ids(db, cash=False) == set()
    assert ids(db, cash=True) == {t for ch, t in wanted.items() if channels[ch]}
    assert on_card not in ids(db, cash=True)  # a card cash advance is borrowing, not own money


def test_a_row_with_no_stored_channel_is_wanted_for_cash_because_its_narration_decides(db: sqlite3.Connection) -> None:
    sav, _ = two(db)
    bare = add_txn(db, sav, "debit", 1000, "2026-03-10", narration="ATW-123456XXXXXX7890-TESTBANK")
    assert bare in ids(db, cash=True) and bare not in ids(db)


def test_the_rows_carry_the_accounts_number_and_kind(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    d = add_txn(db, sav, "debit", 50000, "2026-03-10")
    add_txn(db, cur, "credit", 50000, "2026-03-10")
    row = next(f for f in repo.matchable_rows(db, cash=False) if f.txn.id == d)
    assert row.account_no == "XXXXXXXXXX0001" and row.account_kind == "savings" and row.txn.account_id == sav


def test_the_search_for_partners_uses_an_index_on_amount_and_date(db: sqlite3.Connection) -> None:
    plan = " ".join(r[3] for r in db.execute(
        'EXPLAIN QUERY PLAN SELECT 1 FROM "transaction" o WHERE o.amount_paise = 5 AND o.txn_date BETWEEN ? AND ?',
        ("2026-03-01", "2026-03-07")))
    assert "transaction_amount_date" in plan
