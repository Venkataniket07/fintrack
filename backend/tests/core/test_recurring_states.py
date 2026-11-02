"""The state of each expected payment of a series: paid, due, missed, no statement or upcoming. A payment is called
missed only when a statement covers every day it could have fallen on. All data is invented."""

from datetime import date

import pytest

from app.coverage import Range
from app.recurring import GRACE_DAYS, Occurrence, missed_windows, occurrences, timing

TODAY = date(2026, 10, 25)


def r(a: str, b: str) -> Range:
    return Range(a, b)


FULL = (r("2025-01-01", "2027-12-31"),)


def states(last: str, cadence: str, due_day: int | None, today: date, *ranges: Range) -> list[tuple[str, str]]:
    return [(o.date, o.state) for o in occurrences(last, cadence, due_day, today, ranges)]


def test_every_state_is_reachable_and_the_last_payment_is_paid() -> None:
    got = states("2026-08-15", "monthly", 15, TODAY, *FULL)
    assert got == [("2026-08-15", "paid"), ("2026-09-15", "missed"), ("2026-10-15", "missed"), ("2026-11-15", "upcoming")]
    assert states("2026-09-15", "monthly", 15, date(2026, 10, 17), *FULL)[-1] == ("2026-10-15", "due")


def test_a_month_no_statement_covers_is_no_statement_and_not_missed() -> None:
    gap = (r("2026-08-01", "2026-08-31"), r("2026-10-01", "2026-10-31"))
    assert states("2026-08-15", "monthly", 15, TODAY, *gap) == [
        ("2026-08-15", "paid"), ("2026-09-15", "no_statement"), ("2026-10-15", "missed"), ("2026-11-15", "upcoming")]


def test_dates_after_the_last_covered_day_are_no_statement() -> None:
    got = states("2026-08-15", "monthly", 15, TODAY, r("2026-08-01", "2026-09-10"))
    assert [s for _, s in got] == ["paid", "no_statement", "no_statement", "upcoming"]


def test_nothing_covered_at_all_is_no_statement() -> None:
    assert [s for _, s in states("2026-08-15", "monthly", 15, TODAY)] == ["paid", "no_statement", "no_statement", "upcoming"]


def test_the_edge_of_a_statement_decides_between_missed_and_no_statement() -> None:
    # September's payment could fall on the 15th to the 20th (the grace days included)
    assert states("2026-08-15", "monthly", 15, TODAY, r("2026-08-01", "2026-09-20"))[1] == ("2026-09-15", "missed")
    assert states("2026-08-15", "monthly", 15, TODAY, r("2026-08-01", "2026-09-19"))[1] == ("2026-09-15", "no_statement")
    assert states("2026-08-15", "monthly", 15, TODAY, r("2026-09-15", "2026-12-31"))[1] == ("2026-09-15", "missed")
    assert states("2026-08-15", "monthly", 15, TODAY, r("2026-09-16", "2026-12-31"))[1] == ("2026-09-15", "no_statement")


def test_a_payment_on_a_statements_last_day_counts_and_what_follows_is_not_called_missed() -> None:
    # paid on August 31, the last day a statement covers; September's payment is due on the 30th
    ends_there = states("2026-08-31", "monthly", 31, date(2026, 10, 6), r("2026-07-01", "2026-08-31"))
    assert ends_there == [("2026-08-31", "paid"), ("2026-09-30", "no_statement"), ("2026-10-31", "upcoming")]
    covered = states("2026-08-31", "monthly", 31, date(2026, 10, 6), r("2026-07-01", "2026-10-05"))
    assert covered[:2] == [("2026-08-31", "paid"), ("2026-09-30", "missed")]


def test_a_day_that_varies_is_missed_only_if_the_whole_month_is_covered() -> None:
    # no fixed day: September's payment could fall on any day of the month, then the grace days
    today = date(2026, 10, 10)
    partly = states("2026-08-12", "monthly", None, today, r("2026-08-01", "2026-09-29"))
    assert partly[1] == ("2026-09-12", "no_statement")
    whole = states("2026-08-12", "monthly", None, today, r("2026-08-01", "2026-10-05"))
    assert whole[1] == ("2026-09-12", "missed")
    assert whole[2][1] == "due"  # October's month is running


def test_due_starts_on_the_due_day_and_missed_after_the_grace_days() -> None:
    last = "2026-08-15"
    assert states(last, "monthly", 15, date(2026, 9, 14), *FULL)[-1] == ("2026-09-15", "upcoming")
    assert states(last, "monthly", 15, date(2026, 9, 15), *FULL)[-1] == ("2026-09-15", "due")
    assert states(last, "monthly", 15, date(2026, 9, 15 + GRACE_DAYS), *FULL)[-1] == ("2026-09-15", "due")
    assert states(last, "monthly", 15, date(2026, 9, 16 + GRACE_DAYS), *FULL)[-2:] == [
        ("2026-09-15", "missed"), ("2026-10-15", "upcoming")]


def test_a_due_payment_is_due_even_where_no_statement_reaches_yet() -> None:
    assert states("2026-09-15", "monthly", 15, date(2026, 10, 17), r("2026-09-01", "2026-09-30"))[-1] == ("2026-10-15", "due")


def test_a_weekly_series_is_judged_the_same_way() -> None:
    got = states("2026-10-02", "weekly", None, date(2026, 10, 30), r("2026-09-01", "2026-10-31"))
    assert got == [("2026-10-02", "paid"), ("2026-10-09", "missed"), ("2026-10-16", "missed"),
                   ("2026-10-23", "missed"), ("2026-10-30", "due")]


def test_yearly_and_quarterly_series_step_by_their_cadence() -> None:
    assert states("2025-03-10", "yearly", 10, date(2026, 3, 1), *FULL) == [("2025-03-10", "paid"), ("2026-03-10", "upcoming")]
    got = states("2026-01-05", "quarterly", 5, date(2026, 7, 1), r("2026-01-01", "2026-12-31"))
    assert got == [("2026-01-05", "paid"), ("2026-04-05", "missed"), ("2026-07-05", "upcoming")]


def test_a_last_payment_that_is_not_a_date_gives_nothing() -> None:
    assert occurrences("2026-02-31", "monthly", 15, TODAY, FULL) == []


@pytest.mark.parametrize("last, cadence, due_day, today", [
    ("2026-08-15", "monthly", 15, date(2026, 10, 25)),
    ("2026-08-31", "monthly", 31, date(2026, 12, 2)),
    ("2026-08-12", "monthly", None, date(2026, 11, 20)),
    ("2026-10-02", "weekly", None, date(2026, 10, 30)),
    ("2025-03-10", "yearly", 10, date(2027, 4, 1)),
])
def test_it_agrees_with_the_count_of_missed_payments_the_page_shows_today(
        last: str, cadence: str, due_day: int | None, today: date) -> None:
    got = occurrences(last, cadence, due_day, today, FULL)
    t = timing(last, cadence, due_day, today)
    assert t is not None
    assert [o for o in got if o.state == "missed"] == [o for o in got[1:-1]]
    assert len(got) - 2 == t.missed and got[-1].date == t.next_due
    assert len(missed_windows(last, cadence, due_day, today)) == t.missed


def test_an_occurrence_keeps_to_text_and_states() -> None:
    (o, *_) = occurrences("2026-08-15", "monthly", 15, TODAY, FULL)
    assert o == Occurrence("2026-08-15", "paid")
