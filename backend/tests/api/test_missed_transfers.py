"""The pairs the user is asked about: near misses of the transfer matcher, in a fixed sample. Invented data."""

import sqlite3

from app.repo import transfers as repo
from app.repo.transactions import Transaction
from app.services import transfers as service
from tests.repo.conftest import NOW, add_account, add_link, add_txn

STRANGER = "IMPS-400000000002-SOMEONE ELSE-TESTBANK-XXXXXXXX0003-TRANSFER"


def two(db: sqlite3.Connection) -> tuple[int, int]:
    return add_account(db), add_account(db, "current", "Test Current", "indian_bank")


def pairs(db: sqlite3.Connection, sav: int, cur: int, n: int, first: int = 1) -> list[tuple[int, int]]:
    """n debit/credit pairs of distinct amounts that fit every matching rule but have no evidence."""
    return [(add_txn(db, sav, "debit", (first + i) * 1_000, "2026-03-10", narration=f"{STRANGER} {first + i}"),
             add_txn(db, cur, "credit", (first + i) * 1_000, "2026-03-11", narration=f"{STRANGER} {first + i}"))
            for i in range(n)]


def ids(sample: list[tuple[Transaction, Transaction]]) -> list[tuple[int, int]]:
    return [(d.id, c.id) for d, c in sample]


def answer(db: sqlite3.Connection, debit: int, credit: int, how: str) -> None:
    db.execute("INSERT INTO review_label (kind, debit_txn_id, credit_txn_id, answer, created_at)"
               " VALUES ('missed_transfer', ?, ?, ?, ?)", (debit, credit, how, NOW))


def test_the_sample_is_the_same_on_every_run(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    pairs(db, sav, cur, 30)
    assert ids(service.missed_sample(db)) == ids(service.missed_sample(db))
    assert len(service.missed_sample(db)) == 30


def test_the_sample_is_not_in_date_or_id_order(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    made = pairs(db, sav, cur, 30)
    assert ids(service.missed_sample(db)) != made


def test_the_sample_holds_at_most_fifty_pairs(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    pairs(db, sav, cur, 60)
    assert len(service.missed_sample(db)) == 50


def test_answered_pairs_leave_the_sample_and_count_towards_the_fifty(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    made = pairs(db, sav, cur, 60)
    for d, c in made[:3]:
        answer(db, d, c, "no")
    sample = ids(service.missed_sample(db))
    assert len(sample) == 47 and not set(sample) & set(made[:3])


def test_each_row_is_in_one_pair_at_most(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    d = add_txn(db, sav, "debit", 5_000, "2026-03-10", narration=STRANGER)
    c1 = add_txn(db, cur, "credit", 5_000, "2026-03-10", narration=STRANGER)
    c2 = add_txn(db, cur, "credit", 5_000, "2026-03-11", narration=STRANGER + " 2")
    d2 = add_txn(db, sav, "debit", 5_000, "2026-03-12", narration=STRANGER + " 3")
    sample = ids(service.missed_sample(db))
    rows = [t for pair in sample for t in pair]
    assert len(rows) == len(set(rows)) and len(sample) == 2  # two debits, two credits: two pairs, not four
    assert set(rows) == {d, c1, c2, d2}


def test_a_row_in_a_live_link_never_appears(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    (taken, free) = pairs(db, sav, cur, 2)
    add_link(db, sav, cur, 1_000, taken[0], taken[1], "confirmed")
    assert ids(service.missed_sample(db)) == [free]


def test_a_pair_the_user_rejected_never_appears(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    (gone, kept) = pairs(db, sav, cur, 2)
    add_link(db, sav, cur, 1_000, gone[0], gone[1], "rejected")
    assert ids(service.missed_sample(db)) == [kept]


def test_the_number_answered_is_counted(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    made = pairs(db, sav, cur, 4)
    answer(db, *made[0], "yes")
    answer(db, *made[1], "no")
    assert repo.label_count(db, repo.MISSED_TRANSFER) == 2
