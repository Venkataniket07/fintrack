"""Recurring-series detection: cadence, expected amount and due day from rows. Invented data."""

import random
from datetime import date, timedelta

from app.recurring import Row, Series, _due_day, _late_by, changing_amount_groups, detect, missed_windows


def row(i: int, day: str, amount: int = 1_500_000, party: int = 7, direction: str = "debit", account: int = 1) -> Row:
    return Row(i, account, party, direction, day, amount)


def monthly(day: int, months: list[tuple[int, int]], amount: int = 1_500_000, start_id: int = 1,
            direction: str = "debit") -> list[Row]:
    """One row per (year, month); a day past the month's end is the month's last day."""
    out: list[Row] = []
    for n, (y, m) in enumerate(months):
        last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
        out.append(row(start_id + n, f"{y}-{m:02d}-{min(day, last):02d}", amount, direction=direction))
    return out


def only(rows: list[Row]) -> Series:
    found = detect(rows)
    assert len(found) == 1, found
    return found[0]


H1_2026 = [(2026, m) for m in range(1, 7)]


def test_an_emi_on_one_day_is_monthly_with_that_due_day() -> None:
    s = only(monthly(5, H1_2026))
    assert (s.cadence, s.due_day, s.expected_amount_paise) == ("monthly", 5, 1_500_000)
    assert s.txn_ids == (1, 2, 3, 4, 5, 6)
    assert (s.first_date, s.last_date) == ("2026-01-05", "2026-06-05")


def test_a_day_past_the_month_end_is_clamped_and_keeps_the_due_day() -> None:
    s = only(monthly(31, [(2026, 1), (2026, 2), (2026, 3), (2026, 4)]))
    assert (s.cadence, s.due_day) == ("monthly", 31)


def test_the_thirtieth_in_february_still_fits_due_day_30() -> None:
    s = only(monthly(30, [(2026, 1), (2026, 2), (2026, 3)]))
    assert s.due_day == 30


def moved(rows: list[Row], index: int, day: str) -> list[Row]:
    rows[index] = row(rows[index].id, day, rows[index].amount_paise, direction=rows[index].direction)
    return rows


# A bank holiday or weekend moves a payment to a later working day.
def test_a_payment_moved_by_a_weekend_keeps_the_due_day() -> None:
    s = only(moved(monthly(5, H1_2026), 3, "2026-04-06"))  # 5 April 2026 is a Sunday
    assert (s.cadence, s.due_day) == ("monthly", 5)


def test_a_payment_moved_up_to_three_days_by_a_holiday_keeps_the_due_day() -> None:
    assert only(moved(monthly(5, H1_2026), 2, "2026-03-06")).due_day == 5  # a Friday, 1 day after
    assert only(moved(monthly(5, H1_2026), 4, "2026-05-08")).due_day == 5  # a Friday, 3 days after: the most


def test_a_payment_that_lands_on_a_weekend_is_not_a_working_day_move() -> None:
    assert only(moved(monthly(5, H1_2026), 1, "2026-02-07")).due_day is None  # a Saturday


def test_a_payment_a_day_early_has_no_due_day() -> None:
    assert only(moved(monthly(5, H1_2026), 3, "2026-04-04")).due_day is None  # a bank does not pay early


def test_a_payment_moved_more_than_three_days_has_no_due_day() -> None:
    assert only(moved(monthly(5, H1_2026), 3, "2026-04-09")).due_day is None


def test_most_rows_must_be_on_the_due_day_itself() -> None:
    rows = [row(1, "2026-01-06"), row(2, "2026-02-06"), row(3, "2026-03-05"), row(4, "2026-04-07")]
    assert only(rows).due_day is None  # 1 of 4 on the 5th, and nothing else fits


def test_the_due_day_is_the_one_most_rows_are_on() -> None:
    assert only(monthly(6, H1_2026)).due_day == 6  # not 3, which would also fit every row


def test_a_month_end_payment_moved_into_the_next_month_keeps_its_due_day() -> None:
    days = ["2025-10-31", "2025-11-30", "2025-12-31", "2026-02-02", "2026-02-28", "2026-03-31"]
    s = only([row(i + 1, d) for i, d in enumerate(days)])  # 31 Jan 2026 is a Saturday: paid on Monday 2 February
    assert (s.cadence, s.due_day) == ("monthly", 31)


def test_rent_paid_on_different_days_is_monthly_with_no_due_day() -> None:
    days = ["2026-01-02", "2026-02-09", "2026-03-04", "2026-04-11"]
    s = only([row(i + 1, d, 2_500_000) for i, d in enumerate(days)])
    assert (s.cadence, s.due_day, s.expected_amount_paise) == ("monthly", None, 2_500_000)


def test_insurance_every_three_months_is_quarterly() -> None:
    s = only([row(1, "2026-01-14", 400_000), row(2, "2026-04-02", 400_000), row(3, "2026-07-20", 400_000)])
    assert (s.cadence, s.due_day) == ("quarterly", None)


def test_every_six_months_is_half_yearly() -> None:
    s = only([row(1, "2025-02-10", 900_000), row(2, "2025-08-11", 900_000), row(3, "2026-02-09", 900_000)])
    assert s.cadence == "half_yearly"


def test_a_premium_paid_twice_a_year_apart_is_yearly() -> None:
    s = only([row(1, "2024-03-18", 1_200_000), row(2, "2025-03-21", 1_200_000)])
    assert (s.cadence, s.due_day) == ("yearly", None)


def test_a_fixed_day_quarterly_debit_keeps_its_due_day() -> None:
    s = only(monthly(15, [(2026, 1), (2026, 4), (2026, 7), (2026, 10)]))
    assert (s.cadence, s.due_day) == ("quarterly", 15)


def test_weekly_needs_four_rows_and_has_no_due_day() -> None:
    weekly = [row(i + 1, (date(2026, 3, 2) + timedelta(days=7 * i)).isoformat()) for i in range(4)]
    s = only(weekly)
    assert (s.cadence, s.due_day) == ("weekly", None)
    assert detect(weekly[:3]) == []


def test_two_rows_a_month_apart_are_not_a_series() -> None:
    assert detect(monthly(5, [(2026, 1), (2026, 2)])) == []


def test_different_amounts_are_not_one_series() -> None:
    rows = [row(1, "2026-01-05", 100_000), row(2, "2026-02-05", 110_000), row(3, "2026-03-05", 120_000)]
    assert detect(rows) == []


def test_a_row_with_another_amount_stays_out_of_the_series() -> None:
    rows = monthly(5, H1_2026[:3]) + [row(9, "2026-02-20", 77_700)]
    s = only(rows)
    assert 9 not in s.txn_ids and s.txn_ids == (1, 2, 3)


def test_many_rows_a_month_are_not_a_monthly_series() -> None:
    rows = [row(i + 1, f"2026-0{m}-{d:02d}", 2_000) for i, (m, d) in enumerate(
        (m, d) for m in (1, 2, 3) for d in (3, 10, 17, 24))]
    assert [s for s in detect(rows) if s.cadence == "monthly"] == []


def test_two_rows_in_one_month_stay_in_one_series() -> None:
    rows = [row(1, "2026-01-05"), row(2, "2026-02-05"), row(3, "2026-03-05"), row(4, "2026-04-05"),
            row(5, "2026-04-20")]
    assert only(rows).txn_ids == (1, 2, 3, 4, 5)  # two in April: the accepted same-amount clash


def test_a_run_with_too_many_missing_months_is_not_a_series() -> None:
    assert detect(monthly(5, [(2026, 1), (2026, 2), (2026, 7)])) == []


def test_one_missing_month_still_is_a_series() -> None:
    s = only(monthly(5, [(2026, 1), (2026, 2), (2026, 4), (2026, 5)]))
    assert (s.cadence, s.due_day, len(s.txn_ids)) == ("monthly", 5, 4)


def test_a_row_with_a_date_that_is_not_real_is_skipped() -> None:
    rows = monthly(5, H1_2026[:3]) + [row(9, "2026-13-45")]
    assert only(rows).txn_ids == (1, 2, 3)


def test_each_party_account_and_direction_is_its_own_group() -> None:
    a = monthly(5, H1_2026[:3])
    b = [Row(10 + r.id, 2, r.party_id, r.direction, r.txn_date, r.amount_paise) for r in a]  # another account
    c = [Row(20 + r.id, 1, 8, r.direction, r.txn_date, r.amount_paise) for r in a]  # another party
    d = monthly(5, H1_2026[:3], start_id=30, direction="credit")
    found = detect(a + b + c + d)
    assert sorted((s.account_id, s.party_id, s.direction) for s in found) == [
        (1, 7, "credit"), (1, 7, "debit"), (1, 8, "debit"), (2, 7, "debit")]


def test_two_amounts_to_one_party_are_two_series() -> None:
    rows = monthly(5, H1_2026[:3]) + monthly(20, H1_2026[:3], amount=99_900, start_id=10)
    found = detect(rows)
    assert sorted(s.expected_amount_paise for s in found) == [99_900, 1_500_000]


def test_a_salary_on_the_first_has_a_due_day() -> None:
    s = only(monthly(1, H1_2026[:4], direction="credit"))
    assert (s.direction, s.cadence, s.due_day) == ("credit", "monthly", 1)


def test_a_salary_moved_by_a_weekend_keeps_its_due_day() -> None:
    months = [(2026, m) for m in range(6, 11)]
    s = only(moved(monthly(1, months, direction="credit"), 2, "2026-08-03"))  # 1 August 2026 is a Saturday
    assert (s.direction, s.due_day) == ("credit", 1)


def test_the_result_does_not_depend_on_the_order_of_the_rows() -> None:
    rows = monthly(5, H1_2026)
    assert detect(list(reversed(rows))) == detect(rows)


def test_no_rows_no_series() -> None:
    assert detect([]) == []


# Bills whose amount changes: a group the detector cannot call a series, for the user to judge.
def amounts(values: list[int], day: int = 5, start_id: int = 1) -> list[Row]:
    return [row(start_id + n, f"2026-{n + 1:02d}-{day:02d}", v) for n, v in enumerate(values)]


def test_a_bill_that_changes_within_twenty_percent_is_a_group() -> None:
    rows = amounts([118_000, 130_000, 142_000, 125_000])
    assert detect(rows) == []
    [g] = changing_amount_groups(rows)
    assert (g.account_id, g.party_id, g.direction, g.cadence) == (1, 7, "debit", "monthly")
    assert g.txn_ids == (1, 2, 3, 4)


def test_a_one_off_far_from_the_median_is_left_out_of_the_group() -> None:
    rows = amounts([118_000, 130_000, 142_000]) + [row(9, "2026-03-20", 500_000)]
    [g] = changing_amount_groups(rows)
    assert g.txn_ids == (1, 2, 3)


def test_amounts_too_far_apart_are_not_a_group() -> None:
    assert changing_amount_groups(amounts([100_000, 150_000, 200_000])) == []


def test_fewer_than_three_payments_are_not_a_group() -> None:
    assert changing_amount_groups(amounts([118_000, 130_000])) == []


def test_payments_at_irregular_gaps_are_not_a_group() -> None:
    rows = [row(1, "2026-01-05", 118_000), row(2, "2026-01-20", 130_000), row(3, "2026-01-27", 142_000)]
    assert changing_amount_groups(rows) == []


def test_one_amount_throughout_is_not_a_changing_amount() -> None:
    assert changing_amount_groups(amounts([130_000, 130_000, 130_000])) == []


def test_groups_are_kept_apart_by_account_payee_and_direction() -> None:
    mixed = amounts([118_000, 130_000]) + [row(3, "2026-03-05", 142_000, account=2)]
    assert changing_amount_groups(mixed) == []


# Where each missed payment could have fallen, to compare with what the statements cover.
def test_each_missed_fixed_day_payment_has_a_window_of_its_due_day_plus_grace() -> None:
    got = missed_windows("2026-08-05", "monthly", 5, date(2026, 11, 1))
    assert got == [(date(2026, 9, 5), date(2026, 9, 10)), (date(2026, 10, 5), date(2026, 10, 10))]


def test_a_day_that_varies_could_fall_anywhere_in_its_month() -> None:
    assert missed_windows("2026-08-12", "monthly", None, date(2026, 10, 10)) == [(date(2026, 9, 1), date(2026, 10, 5))]


def test_nothing_missed_gives_no_window() -> None:
    assert missed_windows("2026-08-05", "monthly", 5, date(2026, 9, 7)) == []


def test_a_date_that_is_not_real_gives_no_window() -> None:
    assert missed_windows("2026-02-31", "monthly", 5, date(2026, 11, 1)) == []


def test_the_due_day_stops_at_the_first_row_that_does_not_fit_and_gives_the_same_day_as_testing_every_row() -> None:
    def literal(days: list[date]) -> int | None:
        best: tuple[int, int] | None = None
        for day in range(1, 32):
            late = [_late_by(d, day) for d in days]
            if None in late:
                continue
            exact = late.count(0)
            if exact * 2 > len(days) and (best is None or exact >= best[0]):
                best = exact, day
        return best[1] if best else None

    rng = random.Random(7)
    found = set()
    for _ in range(3000):
        base, n = rng.randint(1, 31), rng.randint(1, 8)
        days = []
        for i in range(n):
            month = date(2024, 1, 1) + timedelta(days=31 * i)
            due = date(month.year, month.month, min(base, 28))
            days.append(due + timedelta(days=rng.choice((0, 0, 0, 1, 2, 3, 5, -1))))
        got = _due_day(days)
        assert got == literal(days)
        found.add(got is None)
    assert found == {True, False}
