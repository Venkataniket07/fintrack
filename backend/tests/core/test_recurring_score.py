"""The score of a recurring series and the reasons it adds up from: pure, from what the series holds. Invented data."""

import pytest

from app.recurring import Reason, score


def points(reasons: tuple[Reason, ...]) -> list[int]:
    return [r.points for r in reasons]


def test_a_long_series_on_a_fixed_day_scores_the_most() -> None:
    total, reasons = score("monthly", 5, 12, "2025-01-05", "2025-12-05")
    assert total == 100
    assert [(r.points, r.text) for r in reasons] == [
        (30, "12 payments seen"),
        (25, "Paid every month it could be seen"),
        (25, "Exactly the same amount every time"),
        (20, "On or just after the 5th every time"),
    ]


def test_each_payment_is_worth_three_points_up_to_ten() -> None:
    assert score("monthly", 5, 3, "2025-01-05", "2025-03-05")[1][0] == Reason(9, "3 payments seen")
    assert score("monthly", 5, 11, "2025-01-05", "2025-11-05")[1][0] == Reason(30, "11 payments seen")


def test_a_short_series_says_so_with_no_points() -> None:
    _, reasons = score("monthly", 5, 3, "2025-01-05", "2025-03-05")
    assert reasons[-1] == Reason(0, "Only 3 payments so far")
    assert "Only" not in " ".join(r.text for r in score("monthly", 5, 4, "2025-01-05", "2025-04-05")[1])


def test_a_day_that_changes_gets_no_points_and_says_so() -> None:
    total, reasons = score("monthly", None, 6, "2025-01-10", "2025-06-12")
    assert reasons[-1] == Reason(0, "The day of the month changes")
    assert total == 18 + 25 + 25


def test_a_gap_in_the_months_lowers_the_regularity_points() -> None:
    _, reasons = score("monthly", 5, 6, "2025-01-05", "2025-12-05")
    assert reasons[1] == Reason(13, "Paid in 6 of 12 months")


def test_other_cadences_name_their_period() -> None:
    assert score("quarterly", 5, 4, "2025-01-05", "2025-10-05")[1][1].text == "Paid every quarter"
    assert score("half_yearly", 5, 3, "2024-01-05", "2025-01-05")[1][1].text == "Paid every half year"
    assert score("yearly", 5, 2, "2024-03-05", "2025-03-05")[1][1].text == "Paid every year"


def test_a_weekly_series_has_no_day_of_the_month() -> None:
    total, reasons = score("weekly", None, 8, "2025-01-03", "2025-02-21")
    assert [r.text for r in reasons] == [
        "8 payments seen",
        "Every week, 6 to 8 days apart",
        "Exactly the same amount every time",
    ]
    assert total == 24 + 25 + 25


@pytest.mark.parametrize("day,words", [(1, "1st"), (2, "2nd"), (3, "3rd"), (4, "4th"), (11, "11th"), (21, "21st"), (22, "22nd")])
def test_the_day_is_said_as_an_ordinal(day: int, words: str) -> None:
    assert score("monthly", day, 5, "2025-01-05", "2025-05-05")[1][-1].text == f"On or just after the {words} every time"


def test_a_day_at_the_end_of_the_month_says_so() -> None:
    assert score("monthly", 31, 5, "2025-01-31", "2025-05-31")[1][-1].text == "At the end of the month every time"


@pytest.mark.parametrize("cadence,day,n,first,last", [
    ("monthly", 5, 12, "2025-01-05", "2025-12-05"), ("monthly", None, 3, "2025-01-10", "2025-03-12"),
    ("quarterly", 7, 5, "2024-01-07", "2025-01-07"), ("yearly", 9, 2, "2024-06-09", "2025-06-09"),
    ("weekly", None, 4, "2025-01-03", "2025-01-24"), ("monthly", 15, 40, "2020-01-15", "2025-12-15"),
])
def test_the_score_is_the_points_added_up_and_never_over_100(cadence: str, day: int | None, n: int, first: str,
                                                              last: str) -> None:
    total, reasons = score(cadence, day, n, first, last)
    assert total == sum(points(reasons)) and 0 <= total <= 100
