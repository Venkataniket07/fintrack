"""Which dates an account's statements cover, and where they do not (task 5.6). Pure; invented data."""

import random

from app.coverage import Coverage, Range, Span, build, uncovered


def span(n: int, start: str, end: str, opening: int | None = None, closing: int | None = None) -> Span:
    return Span(n, start, end, opening, closing)


def ranges(c: Coverage) -> list[tuple[str, str]]:
    return [(r.period_from, r.period_to) for r in c.ranges]


def test_nothing_imported_covers_nothing() -> None:
    assert build([]) == Coverage((), (), ())


def test_one_statement_is_one_range() -> None:
    c = build([span(1, "2026-07-01", "2026-07-31")])
    assert ranges(c) == [("2026-07-01", "2026-07-31")] and c.gaps == () and c.jumps == ()


def test_statements_that_meet_make_one_range() -> None:
    c = build([span(1, "2026-07-01", "2026-07-31"), span(2, "2026-08-01", "2026-08-31")])
    assert ranges(c) == [("2026-07-01", "2026-08-31")] and c.gaps == ()


def test_a_missing_month_is_a_gap() -> None:
    c = build([span(1, "2026-07-01", "2026-07-31"), span(2, "2026-09-01", "2026-09-30")])
    assert ranges(c) == [("2026-07-01", "2026-07-31"), ("2026-09-01", "2026-09-30")]
    assert [(g.period_from, g.period_to, g.days) for g in c.gaps] == [("2026-08-01", "2026-08-31", 31)]


def test_a_one_day_gap_counts_one_day() -> None:
    c = build([span(1, "2026-07-01", "2026-07-30"), span(2, "2026-08-01", "2026-08-31")])
    assert [(g.period_from, g.period_to, g.days) for g in c.gaps] == [("2026-07-31", "2026-07-31", 1)]


def test_the_order_given_does_not_matter() -> None:
    spans = [span(i, f"2026-{m:02d}-01", f"2026-{m:02d}-28") for i, m in enumerate([1, 2, 4, 5, 8], 1)]
    expected = build(spans)
    for seed in range(5):
        shuffled = spans[:]
        random.Random(seed).shuffle(shuffled)
        assert build(shuffled) == expected


def test_overlapping_statements_make_one_range_and_no_gap() -> None:
    c = build([span(1, "2026-07-01", "2026-07-31"), span(2, "2026-07-15", "2026-08-15")])
    assert ranges(c) == [("2026-07-01", "2026-08-15")] and c.gaps == ()


def test_a_pdf_and_a_spreadsheet_of_one_period_are_one_range() -> None:
    c = build([span(1, "2026-07-01", "2026-07-31", 100, 200), span(2, "2026-07-01", "2026-07-31", 100, 200)])
    assert ranges(c) == [("2026-07-01", "2026-07-31")] and c.gaps == () and c.jumps == ()


def test_a_statement_inside_another_changes_nothing() -> None:
    c = build([span(1, "2026-01-01", "2026-12-31", 0, 900), span(2, "2026-03-01", "2026-03-31", 10, 20),
               span(3, "2027-01-01", "2027-01-31", 900, 950)])
    assert ranges(c) == [("2026-01-01", "2027-01-31")] and c.gaps == () and c.jumps == ()


# --- balances at the seams ---

def test_a_closing_balance_that_is_not_the_next_opening_is_a_jump() -> None:
    c = build([span(1, "2026-07-01", "2026-07-31", 100, 5_000), span(2, "2026-08-01", "2026-08-31", 7_000, 9_000)])
    assert len(c.jumps) == 1
    j = c.jumps[0]
    assert (j.previous_import_id, j.next_import_id, j.previous_to, j.next_from) == (1, 2, "2026-07-31", "2026-08-01")
    assert (j.closing_paise, j.opening_paise) == (5_000, 7_000)


def test_matching_balances_are_not_a_jump() -> None:
    c = build([span(1, "2026-07-01", "2026-07-31", 100, 5_000), span(2, "2026-08-01", "2026-08-31", 5_000, 9_000)])
    assert c.jumps == ()


def test_an_unknown_balance_is_not_a_jump() -> None:
    c = build([span(1, "2026-07-01", "2026-07-31", 100, None), span(2, "2026-08-01", "2026-08-31", 5_000, 9_000)])
    assert c.jumps == ()


def test_overlapping_statements_are_not_compared() -> None:
    c = build([span(1, "2026-07-01", "2026-07-31", 100, 5_000), span(2, "2026-07-20", "2026-08-31", 7_000, 9_000)])
    assert c.jumps == ()


def test_a_gap_says_whether_something_is_missing() -> None:
    def gap(closing: int | None, opening: int | None) -> bool | None:
        c = build([span(1, "2026-07-01", "2026-07-31", 0, closing), span(2, "2026-09-01", "2026-09-30", opening, 0)])
        assert len(c.gaps) == 1 and c.jumps == ()  # a gap is reported once, not also as a jump
        return c.gaps[0].balances_match

    assert gap(5_000, 6_000) is False  # something is missing
    assert gap(None, 6_000) is None
    assert gap(5_000, None) is None


def test_dates_between_statements_with_equal_balances_are_not_a_gap() -> None:
    # nothing moved across the dates: the account had no transactions there, so no statement is missing
    c = build([span(1, "2026-07-01", "2026-07-31", 0, 5_000), span(2, "2026-09-01", "2026-09-30", 5_000, 0)])
    assert c.gaps == () and c.jumps == ()
    assert ranges(c) == [("2026-07-01", "2026-09-30")]


def test_periods_inferred_from_the_rows_do_not_show_a_false_gap() -> None:
    # first and last row dates, with the balances worked out from them: the edge days held no rows
    c = build([span(1, "2026-07-03", "2026-07-29", 100, 5_000), span(2, "2026-08-02", "2026-08-30", 5_000, 7_000)])
    assert c.gaps == () and ranges(c) == [("2026-07-03", "2026-08-30")]


def test_a_real_gap_after_a_matched_one_is_still_reported() -> None:
    c = build([span(1, "2026-01-01", "2026-01-31", 0, 100), span(2, "2026-02-05", "2026-02-28", 100, 200),
               span(3, "2026-04-01", "2026-04-30", 999, 0)])
    assert ranges(c) == [("2026-01-01", "2026-02-28"), ("2026-04-01", "2026-04-30")]
    assert [(g.period_from, g.period_to, g.balances_match) for g in c.gaps] == [("2026-03-01", "2026-03-31", False)]


def test_the_balance_seam_is_taken_from_the_statement_that_ends_last() -> None:
    c = build([span(1, "2026-01-01", "2026-06-30", 0, 4_000), span(2, "2026-03-01", "2026-03-31", 1, 2),
               span(3, "2026-07-01", "2026-07-31", 4_000, 6_000)])
    assert c.jumps == () and ranges(c) == [("2026-01-01", "2026-07-31")]


# --- uncovered: the dates of a period that no range covers (task 9.1) ---

def rng(start: str, end: str) -> Range:
    return Range(start, end)


def test_a_period_inside_a_range_has_nothing_uncovered() -> None:
    assert uncovered((rng("2026-07-01", "2026-09-30"),), "2026-08-01", "2026-08-31") == ()


def test_no_ranges_leave_the_whole_period_uncovered() -> None:
    assert uncovered((), "2026-10-01", "2026-10-26") == (rng("2026-10-01", "2026-10-26"),)


def test_dates_after_the_last_range_are_uncovered() -> None:
    assert uncovered((rng("2026-09-01", "2026-10-20"),), "2026-10-01", "2026-10-26") == (rng("2026-10-21", "2026-10-26"),)


def test_dates_before_the_first_range_are_uncovered() -> None:
    assert uncovered((rng("2026-10-10", "2026-10-31"),), "2026-10-01", "2026-10-31") == (rng("2026-10-01", "2026-10-09"),)


def test_a_hole_between_two_ranges_is_uncovered() -> None:
    got = uncovered((rng("2026-07-01", "2026-07-31"), rng("2026-09-01", "2026-09-30")), "2026-07-15", "2026-09-15")
    assert got == (rng("2026-08-01", "2026-08-31"),)


def test_a_range_outside_the_period_changes_nothing() -> None:
    assert uncovered((rng("2025-01-01", "2025-12-31"),), "2026-10-01", "2026-10-26") == (rng("2026-10-01", "2026-10-26"),)


def test_a_one_day_period_is_covered_or_not() -> None:
    assert uncovered((rng("2026-10-05", "2026-10-05"),), "2026-10-05", "2026-10-05") == ()
    assert uncovered((rng("2026-10-05", "2026-10-05"),), "2026-10-06", "2026-10-06") == (rng("2026-10-06", "2026-10-06"),)
