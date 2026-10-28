"""The pairs the user is asked about: near misses of the transfer matcher, in a fixed sample. Invented data."""

import sqlite3

import pytest

from app.repo import transfers as repo
from app.repo.transactions import Transaction
from app.services import transfers as service
from tests.repo.conftest import add_account, add_link, add_txn, count

STRANGER = "IMPS-400000000002-SOMEONE ELSE-TESTBANK-XXXXXXXX0003-TRANSFER"


def two(db: sqlite3.Connection) -> tuple[int, int]:
    return add_account(db), add_account(db, "current", "Test Current", "indian_bank")


def pairs(db: sqlite3.Connection, sav: int, cur: int, n: int, first: int = 1) -> list[tuple[int, int]]:
    """n same-day debit/credit pairs of distinct amounts that fit every matching rule but have no evidence."""
    return [(add_txn(db, sav, "debit", (first + i) * 1_000, "2026-03-10", narration=f"{STRANGER} {first + i}"),
             add_txn(db, cur, "credit", (first + i) * 1_000, "2026-03-10", narration=f"{STRANGER} {first + i}"))
            for i in range(n)]


def ids(sample: list[tuple[Transaction, Transaction]]) -> list[tuple[int, int]]:
    return [(d.id, c.id) for d, c in sample]


def answer(db: sqlite3.Connection, debit: int, credit: int, how: str) -> None:
    service.answer_missed(db, debit, credit, how)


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
    c2 = add_txn(db, cur, "credit", 5_000, "2026-03-10", narration=STRANGER + " 2")
    d2 = add_txn(db, sav, "debit", 5_000, "2026-03-10", narration=STRANGER + " 3")
    sample = ids(service.missed_sample(db))
    rows = [t for pair in sample for t in pair]
    assert len(rows) == len(set(rows)) and len(sample) == 2  # two debits, two credits: two pairs, not four
    assert set(rows) == {d, c1, c2, d2}


def test_only_pairs_on_the_same_day_are_asked(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [same] = pairs(db, sav, cur, 1)
    d = add_txn(db, sav, "debit", 9_000, "2026-03-10", narration=STRANGER + " 9")
    c = add_txn(db, cur, "credit", 9_000, "2026-03-12", narration=STRANGER + " 9")
    assert ids(service.missed_sample(db)) == [same]
    assert (d, c) in ids(service.near_misses(db))  # still a near miss, only not asked
    assert service.answer_missed(db, d, c, "no") is None  # and an old answer or a direct request still works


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


def links(db: sqlite3.Connection) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in db.execute("SELECT status, source FROM transfer_link ORDER BY id")]


def test_yes_makes_a_confirmed_link_by_hand_and_the_pair_is_not_asked_again(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c), other] = pairs(db, sav, cur, 2)
    view = service.answer_missed(db, d, c, "yes")
    assert view is not None and (view.link.debit_txn_id, view.link.credit_txn_id) == (d, c)
    assert links(db) == [("confirmed", "manual")]
    assert ids(service.missed_sample(db)) == [other]
    assert repo.label_count(db, repo.MISSED_TRANSFER) == 1


def test_no_changes_no_link_and_the_pair_never_comes_back(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c), other] = pairs(db, sav, cur, 2)
    assert service.answer_missed(db, d, c, "no") is None
    assert count(db, "transfer_link") == 0
    assert ids(service.missed_sample(db)) == [other]
    assert (d, c) in repo.labelled_pairs(db, repo.MISSED_TRANSFER)
    service.run_matcher(db)  # the matcher does not bring it back either
    assert count(db, "transfer_link") == 0 and ids(service.missed_sample(db)) == [other]


def test_a_pair_cannot_be_answered_twice(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c)] = pairs(db, sav, cur, 1)
    service.answer_missed(db, d, c, "no")
    with pytest.raises(service.AlreadyAnswered):
        service.answer_missed(db, d, c, "yes")
    assert count(db, "transfer_link") == 0 and repo.label_count(db, repo.MISSED_TRANSFER) == 1


def test_a_yes_answered_pair_cannot_be_answered_again_after_an_unlink(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c)] = pairs(db, sav, cur, 1)
    view = service.answer_missed(db, d, c, "yes")
    assert view is not None
    service.unlink(db, view.link.id)
    assert service.missed_sample(db) == []  # free again, but the user has already said what it is
    with pytest.raises(service.AlreadyAnswered):
        service.answer_missed(db, d, c, "no")


def test_a_pair_that_is_not_a_near_miss_is_refused_and_nothing_is_stored(db: sqlite3.Connection) -> None:
    sav, cur = two(db)
    [(d, c)] = pairs(db, sav, cur, 1)
    far = add_txn(db, cur, "credit", 9_000, "2026-04-20", narration="FAR")
    for pair in ((d, far), (c, d), (d, c + 999)):
        with pytest.raises(service.NotANearMiss):
            service.answer_missed(db, *pair, "yes")
    assert count(db, "transfer_link") == 0 and repo.label_count(db, repo.MISSED_TRANSFER) == 0


@pytest.mark.parametrize("how", ["skip", "", "YES", "maybe"])
def test_only_yes_and_no_are_answers(db: sqlite3.Connection, how: str) -> None:
    sav, cur = two(db)
    [(d, c)] = pairs(db, sav, cur, 1)
    with pytest.raises(service.InvalidAnswer):
        service.answer_missed(db, d, c, how)
    assert ids(service.missed_sample(db)) == [(d, c)]  # a skipped pair is still asked
    assert repo.label_count(db, repo.MISSED_TRANSFER) == 0


def test_a_yes_that_cannot_link_stores_no_answer(db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    sav, cur = two(db)
    [(d, c)] = pairs(db, sav, cur, 1)

    def refuse(*args: object, **kwargs: object) -> None:
        raise service.AlreadyLinked("taken a moment ago")

    monkeypatch.setattr(service, "link_manually", refuse)
    with pytest.raises(service.AlreadyLinked):
        service.answer_missed(db, d, c, "yes")
    assert repo.label_count(db, repo.MISSED_TRANSFER) == 0 and ids(service.missed_sample(db)) == [(d, c)]
