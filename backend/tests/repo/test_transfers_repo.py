"""repo/transfers.py: reading free rows, writing and deciding links. Invented data."""

import sqlite3

import pytest

from app.repo import transfers as repo
from app.repo.transfers import LinkConflict, NewLink
from tests.repo.conftest import add_account, add_link, add_txn, count


def pair(db: sqlite3.Connection, amount: int = 50000) -> tuple[int, int, int, int]:
    """(savings, current, debit txn in savings, credit txn in current)"""
    sav, cur = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    return sav, cur, add_txn(db, sav, "debit", amount), add_txn(db, cur, "credit", amount)


def new(sav: int, cur: int, d: int | None, c: int | None, amount: int = 50000, status: str = "suggested",
        source: str = "matcher", score: int | None = 70) -> NewLink:
    return NewLink(amount, sav, d, cur, c, status, source, score)


# --- free rows ---

def test_free_rows_leave_out_rows_in_a_live_link(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    free = add_txn(db, sav, "debit", 777, "2026-01-06")
    assert {f.txn.id for f in repo.free_rows(db)} == {d, c, free}
    add_link(db, sav, cur, 50000, d, c, "suggested")
    assert {f.txn.id for f in repo.free_rows(db)} == {free}


def test_a_rejected_link_does_not_hold_its_rows(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    add_link(db, sav, cur, 50000, d, c, "rejected")
    assert {f.txn.id for f in repo.free_rows(db)} == {d, c}


def test_free_rows_carry_the_accounts_number(db: sqlite3.Connection) -> None:
    sav, _, d, _ = pair(db)
    row = next(f for f in repo.free_rows(db) if f.txn.id == d)
    assert row.account_no == "XXXXXXXXXX0001" and row.txn.account_id == sav


# --- rejected memory ---

def test_rejected_pairs_and_sweeps_are_remembered(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    add_link(db, sav, cur, 50000, d, c, "rejected")
    mod = add_account(db, "deposit", "Test MOD", "sbi", parent=sav)
    sweep = add_txn(db, sav, "debit", 500000, "2026-02-01")
    add_link(db, sav, mod, 500000, sweep, None, "rejected")
    add_link(db, sav, cur, 50000, add_txn(db, sav, "debit", 50000, "2026-03-01"),
             add_txn(db, cur, "credit", 50000, "2026-03-01"), "suggested")
    assert repo.rejected_pairs(db) == {(d, c)}
    assert repo.rejected_one_sided(db) == {(sweep, mod)}


def test_a_rejected_cash_deposit_is_remembered_by_its_credit_row(db: sqlite3.Connection) -> None:
    sav = add_account(db)
    cash = add_account(db, "cash", "Test Cash", None)
    atm = add_txn(db, sav, "debit", 500000, "2026-02-01")
    cdm = add_txn(db, sav, "credit", 750000, "2026-02-02")
    add_link(db, sav, cash, 500000, atm, None, "rejected")
    add_link(db, cash, sav, 750000, None, cdm, "rejected")
    add_link(db, cash, sav, 900, None, add_txn(db, sav, "credit", 900, "2026-02-03"), "suggested")
    assert repo.rejected_one_sided(db) == {(atm, cash)}
    assert repo.rejected_one_sided_credits(db) == {(cdm, cash)}


def test_cash_accounts_are_listed_in_id_order(db: sqlite3.Connection) -> None:
    add_account(db)
    one = add_account(db, "cash", "Test Cash One", None)
    add_account(db, "deposit", "Test MOD", "sbi")
    two = add_account(db, "cash", "Test Cash Two", None)
    assert repo.cash_accounts(db) == [one, two]


# --- insert ---

def test_insert_links_writes_all(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    sweep_mod = add_account(db, "deposit", "Test MOD", "sbi", parent=sav)
    sweep = add_txn(db, sav, "debit", 900, "2026-02-01")
    ids = repo.insert_links(db, [new(sav, cur, d, c), new(sav, sweep_mod, sweep, None, 900)])
    assert len(ids) == 2 and count(db, "transfer_link") == 2
    link = repo.get_link(db, ids[0])
    assert link is not None and (link.status, link.source, link.score, link.decided_at) == ("suggested", "matcher", 70, None)
    assert link.created_at.startswith("20")


def test_insert_links_is_all_or_nothing(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    other = add_txn(db, sav, "debit", 50000, "2026-01-07")
    other_c = add_txn(db, cur, "credit", 50000, "2026-01-07")
    with pytest.raises(LinkConflict):
        repo.insert_links(db, [new(sav, cur, other, other_c), new(sav, cur, d, c), new(sav, cur, d, c)])
    assert count(db, "transfer_link") == 0


def test_a_row_cannot_be_in_two_live_links(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    other_c = add_txn(db, cur, "credit", 50000, "2026-01-06")
    repo.insert_links(db, [new(sav, cur, d, c)])
    with pytest.raises(LinkConflict):
        repo.insert_links(db, [new(sav, cur, d, other_c)])
    assert count(db, "transfer_link") == 1


def test_legs_that_do_not_fit_are_a_conflict(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    with pytest.raises(LinkConflict):
        repo.insert_links(db, [new(sav, cur, d, c, amount=49999)])


def test_a_confirmed_link_stores_the_time_it_was_decided(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    (i,) = repo.insert_links(db, [new(sav, cur, d, c, status="confirmed", source="manual", score=None)])
    link = repo.get_link(db, i)
    assert link is not None and link.decided_at is not None and link.score is None


# --- deciding ---

def test_set_status_moves_a_link_only_from_the_expected_status(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    (i,) = repo.insert_links(db, [new(sav, cur, d, c)])
    assert repo.set_status(db, i, "confirmed", "rejected") is False  # it is suggested
    assert repo.set_status(db, i, "suggested", "confirmed") is True
    link = repo.get_link(db, i)
    assert link is not None and link.status == "confirmed" and link.decided_at is not None
    assert repo.set_status(db, i, "confirmed", "suggested") is True
    link = repo.get_link(db, i)
    assert link is not None and link.status == "suggested" and link.decided_at is None


def test_restoring_a_rejected_link_fails_when_a_row_has_since_been_linked(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    (old,) = repo.insert_links(db, [new(sav, cur, d, c)])
    assert repo.set_status(db, old, "suggested", "rejected")
    other_c = add_txn(db, cur, "credit", 50000, "2026-01-06")
    repo.insert_links(db, [new(sav, cur, d, other_c)])
    with pytest.raises(LinkConflict):
        repo.set_status(db, old, "rejected", "suggested")
    link = repo.get_link(db, old)
    assert link is not None and link.status == "rejected"


def test_delete_removes_only_the_named_link(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    (i,) = repo.insert_links(db, [new(sav, cur, d, c, status="confirmed", source="manual", score=None)])
    assert repo.delete_link(db, i) is True and repo.delete_link(db, i) is False
    assert count(db, "transfer_link") == 0


# --- listing ---

def test_list_links_filters_by_status_newest_first_and_pages(db: sqlite3.Connection) -> None:
    sav, cur = add_account(db), add_account(db, "current", "Test Current", "indian_bank")
    ids = []
    for day in ("2026-01-05", "2026-01-06", "2026-01-07"):
        ids.append(add_link(db, sav, cur, 100, add_txn(db, sav, "debit", 100, day), add_txn(db, cur, "credit", 100, day)))
    add_link(db, sav, cur, 100, add_txn(db, sav, "debit", 100, "2026-01-08"), add_txn(db, cur, "credit", 100, "2026-01-08"),
             "confirmed")
    page, total = repo.list_links(db, "suggested", 2, 0)
    assert total == 3 and [link.id for link in page] == [ids[2], ids[1]]  # newest transaction date first
    page, total = repo.list_links(db, "suggested", 2, 2)
    assert total == 3 and [link.id for link in page] == [ids[0]]
    assert repo.link_counts(db) == {"suggested": 3, "confirmed": 1, "rejected": 0}


def test_list_orders_a_one_sided_link_by_its_row(db: sqlite3.Connection) -> None:
    sav = add_account(db, bank="sbi")
    mod = add_account(db, "deposit", "Test MOD", "sbi", parent=sav)
    early = add_link(db, sav, mod, 100, add_txn(db, sav, "debit", 100, "2026-01-01"), None)
    late = add_link(db, sav, mod, 100, add_txn(db, sav, "debit", 100, "2026-02-01"), None)
    page, _ = repo.list_links(db, "suggested", 10, 0)
    assert [link.id for link in page] == [late, early]


def test_live_links_for_rows(db: sqlite3.Connection) -> None:
    sav, cur, d, c = pair(db)
    free = add_txn(db, sav, "debit", 5, "2026-01-09")
    rejected_c = add_txn(db, cur, "credit", 7, "2026-01-09")
    rejected_d = add_txn(db, sav, "debit", 7, "2026-01-09")
    add_link(db, sav, cur, 7, rejected_d, rejected_c, "rejected")
    i = add_link(db, sav, cur, 50000, d, c, "confirmed")
    live = repo.live_links(db, [d, c, free, rejected_d])
    assert live == {d: (i, "confirmed"), c: (i, "confirmed")}
    assert repo.live_links(db, []) == {}


def test_accounts_with_parent_deposits(db: sqlite3.Connection) -> None:
    sav = add_account(db, bank="sbi")
    other = add_account(db, "current", "Test Current", "indian_bank")
    m1 = add_account(db, "deposit", "Test MOD One", "sbi", parent=sav)
    assert repo.deposits_by_parent(db) == {sav: [m1]}
    m2 = add_account(db, "deposit", "Test MOD Two", "sbi", parent=sav)
    assert repo.deposits_by_parent(db) == {sav: [m1, m2]}
    assert other not in repo.deposits_by_parent(db)
