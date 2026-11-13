"""When a series is next due and how many payments it has missed. Pure; invented dates."""

from datetime import date

import pytest

from app.recurring import GRACE_DAYS, Timing, timing


def d(text: str) -> date:
    return date.fromisoformat(text)


def test_the_grace_is_five_days() -> None:
    assert GRACE_DAYS == 5


@pytest.mark.parametrize("today, next_due, missed", [
    ("2026-03-20", "2026-04-05", 0),  # not due yet
    ("2026-04-05", "2026-04-05", 0),  # due today
    ("2026-04-10", "2026-04-05", 0),  # late, still in the grace
    ("2026-04-11", "2026-05-05", 1),  # the grace has passed: April was missed
    ("2026-05-20", "2026-06-05", 2),
    ("2026-06-11", "2026-07-05", 3),
])
def test_an_emi_on_the_fifth(today: str, next_due: str, missed: int) -> None:
    assert timing("2026-03-05", "monthly", 5, d(today)) == Timing(next_due, missed)


def test_a_month_end_day_clamps_in_a_short_month() -> None:
    assert timing("2026-01-31", "monthly", 31, d("2026-02-10")) == Timing("2026-02-28", 0)
    assert timing("2026-01-31", "monthly", 31, d("2026-03-10")) == Timing("2026-03-31", 1)


def test_the_day_30_clamps_in_february_and_not_in_april() -> None:
    assert timing("2026-01-30", "monthly", 30, d("2026-02-01")) == Timing("2026-02-28", 0)
    assert timing("2026-03-30", "monthly", 30, d("2026-04-01")) == Timing("2026-04-30", 0)


def test_the_year_turns_over() -> None:
    assert timing("2025-12-05", "monthly", 5, d("2025-12-20")) == Timing("2026-01-05", 0)


def test_a_clamped_row_does_not_pull_the_next_due_day_down() -> None:
    # a payment made on the 28th for a "31st" series: the next one is still the 31st
    assert timing("2026-02-28", "monthly", 31, d("2026-03-01")) == Timing("2026-03-31", 0)


def test_a_payment_three_days_late_is_not_missed() -> None:
    assert timing("2026-03-05", "monthly", 5, d("2026-04-08")) == Timing("2026-04-05", 0)  # moved by a holiday


def test_a_month_end_payment_that_landed_in_the_next_month_counts_for_the_month_before() -> None:
    # 31 January paid on Monday 2 February: the next one is due 28 February, not 31 March
    assert timing("2026-02-02", "monthly", 31, d("2026-02-10")) == Timing("2026-02-28", 0)
    assert timing("2026-02-02", "monthly", 31, d("2026-03-10")) == Timing("2026-03-31", 1)


def test_a_payment_on_the_first_of_a_month_with_an_early_due_day_is_that_months() -> None:
    assert timing("2026-03-01", "monthly", 1, d("2026-03-10")) == Timing("2026-04-01", 0)


def test_quarterly_and_half_yearly_steps() -> None:
    assert timing("2026-01-10", "quarterly", 10, d("2026-04-01")) == Timing("2026-04-10", 0)
    assert timing("2026-01-10", "quarterly", 10, d("2026-05-01")) == Timing("2026-07-10", 1)
    assert timing("2026-01-10", "half_yearly", 10, d("2026-06-01")) == Timing("2026-07-10", 0)


@pytest.mark.parametrize("today, next_due, missed", [
    ("2026-04-20", "2026-04-03", 0),  # inside April: it may still come
    ("2026-05-05", "2026-04-03", 0),  # April's end plus the grace
    ("2026-05-06", "2026-05-03", 1),
])
def test_rent_is_due_by_the_end_of_the_month(today: str, next_due: str, missed: int) -> None:
    assert timing("2026-03-03", "monthly", None, d(today)) == Timing(next_due, missed)


def test_a_late_day_in_a_short_month_is_clamped() -> None:
    assert timing("2026-01-31", "monthly", None, d("2026-02-01")) == Timing("2026-02-28", 0)


def test_a_quarter_ending_in_a_short_month_is_clamped() -> None:
    assert timing("2026-03-31", "quarterly", None, d("2026-06-01")) == Timing("2026-06-30", 0)


def test_a_yearly_premium() -> None:
    assert timing("2025-06-15", "yearly", None, d("2026-06-01")) == Timing("2026-06-15", 0)
    assert timing("2025-06-15", "yearly", None, d("2026-07-10")) == Timing("2027-06-15", 1)


def test_a_weekly_series_is_a_week_on() -> None:
    assert timing("2026-03-02", "weekly", None, d("2026-03-12")) == Timing("2026-03-09", 0)
    assert timing("2026-03-02", "weekly", None, d("2026-03-20")) == Timing("2026-03-16", 1)


def test_a_payment_dated_after_today_is_not_missed() -> None:
    assert timing("2026-05-05", "monthly", 5, d("2026-04-01")) == Timing("2026-06-05", 0)


def test_text_that_is_not_a_date_gives_nothing() -> None:
    assert timing("2026-02-30", "monthly", 5, d("2026-03-01")) is None


def test_a_series_whose_last_date_is_far_in_the_future_has_no_timing() -> None:
    from app.recurring import missed_windows, occurrences
    today = d("2026-11-13")
    assert timing("9999-12-31", "monthly", None, today) is None
    assert missed_windows("9999-12-31", "monthly", 31, today) == []
    assert occurrences("9999-12-31", "monthly", None, today, ()) == []
