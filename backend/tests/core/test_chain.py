"""Which way a statement's rows run, found from the running balance (task 13.3). Invented data."""

from collections.abc import Sequence

import pytest

from app import chain

Rows = Sequence[tuple[str, int, int | None]]  # (date, signed change, balance); read-only, so tuples with int fit

# (date, signed change, balance): a true chain, oldest first.
DAY1 = [("2026-07-01", -1000, 9000), ("2026-07-01", 500, 9500), ("2026-07-01", -200, 9300)]
DAY2 = [("2026-07-02", -300, 9000), ("2026-07-02", -100, 8900)]
TRUE = DAY1 + DAY2


def order_of(rows: Rows) -> list[int]:
    return chain.chronological([r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows])


def after(rows: Rows) -> Rows:
    return [rows[i] for i in order_of(rows)]


def test_an_oldest_first_file_keeps_its_order() -> None:
    assert order_of(TRUE) == [0, 1, 2, 3, 4]


def test_a_newest_first_file_is_read_backwards() -> None:
    assert after(TRUE[::-1]) == TRUE


def test_days_newest_first_with_each_day_oldest_first_is_put_in_order() -> None:
    mixed = DAY2 + DAY1
    assert after(mixed) == TRUE


def test_a_one_day_file_newest_first_is_put_in_order() -> None:
    assert after(DAY1[::-1]) == DAY1


def test_one_day_in_any_order_is_put_in_order() -> None:
    assert after([DAY1[1], DAY1[2], DAY1[0]]) == DAY1


def test_a_payment_a_refund_and_the_same_payment_again_all_stay() -> None:
    rows = [("2026-07-01", -500, 9500), ("2026-07-01", 500, 10_000), ("2026-07-01", -500, 9500)]
    assert order_of(rows) == [0, 1, 2]  # already a chain: untouched
    shuffled = [rows[1], rows[0], rows[2]]
    assert sorted(order_of(shuffled)) == [0, 1, 2]
    assert chain.breaks(order_of(shuffled), [r[1] for r in shuffled], [r[2] for r in shuffled]) == []


def test_a_file_that_is_already_a_chain_is_never_reordered() -> None:
    rows = [("2026-07-01", -500, 9500), ("2026-07-01", 500, 10_000), ("2026-07-01", -500, 9500)]
    assert after(rows) == rows


def test_a_real_break_is_not_hidden_by_reordering() -> None:
    bad = [DAY1[0], ("2026-07-01", 500, 9999), DAY1[2]]  # the middle balance is wrong
    assert order_of(bad) == [0, 1, 2]
    assert chain.breaks(order_of(bad), [r[1] for r in bad], [r[2] for r in bad]) == [1, 2]


def test_a_file_with_a_day_that_cannot_be_made_a_chain_is_left_as_written() -> None:
    broken_day = [("2026-07-03", -100, 8000), ("2026-07-03", -100, 7000)]  # does not follow 8900
    rows = DAY2 + DAY1 + broken_day  # not oldest first by date either: dates run 02, 01, 03
    assert order_of(rows) == [0, 1, 2, 3, 4, 5, 6]  # the break is reported, nothing is rearranged


def test_rows_without_a_balance_do_not_stop_the_chain() -> None:
    rows: list[tuple[str, int, int | None]] = [DAY1[0], DAY1[1], ("2026-07-01", -50, None)]
    assert order_of(rows) == [0, 1, 2]
    assert chain.breaks(order_of(rows), [r[1] for r in rows], [r[2] for r in rows]) == []


def test_a_day_with_a_missing_balance_is_left_as_written() -> None:
    rows: list[tuple[str, int, int | None]] = [DAY1[1], ("2026-07-01", 500, None), DAY1[0]]
    assert order_of(rows) == [0, 1, 2]


@pytest.mark.parametrize("n", [0, 1])
def test_nothing_to_order(n: int) -> None:
    rows = TRUE[:n]
    assert order_of(rows) == list(range(n))


def test_breaks_start_from_the_opening_balance_when_given() -> None:
    rows = DAY1
    deltas, bals = [r[1] for r in rows], [r[2] for r in rows]
    assert chain.breaks([0, 1, 2], deltas, bals, opening=10_000) == []
    assert chain.breaks([0, 1, 2], deltas, bals, opening=10_500) == [0]


def test_a_large_one_day_file_is_ordered_quickly() -> None:
    n = 20_000
    rows: list[tuple[str, int, int | None]] = []
    bal = 1_000_000
    for i in range(n):
        delta = -(i % 7 + 1) if i % 3 else (i % 5 + 1)
        bal += delta
        rows.append(("2026-07-01", delta, bal))
    ordered = after(rows[::-1])  # a balance recurs, so more than one order chains: any of them will do
    assert sorted(ordered) == sorted(rows)
    assert chain.breaks(range(n), [r[1] for r in ordered], [r[2] for r in ordered]) == []


def test_a_day_with_a_wrong_balance_is_reported_and_not_the_days_around_it() -> None:
    bad_day = [DAY1[0], ("2026-07-01", 500, 9999), DAY1[2]]  # the middle balance is wrong
    next_day = [("2026-07-02", -400, 8900), ("2026-07-02", -100, 8800)]  # follows the true 9300
    rows = next_day + bad_day  # days newest first, each day oldest first
    order = order_of(rows)
    assert order == [2, 3, 4, 0, 1]  # the bad day as written, then the next day
    assert chain.breaks(order, [r[1] for r in rows], [r[2] for r in rows]) == [3, 4]
