from decimal import Decimal

import pytest

from app.money import MoneyError, fmt, plain, to_paise


@pytest.mark.parametrize("v,paise", [
    (None, None), ("", None), ("  ", None), ("-", None), (float("nan"), None),
    (0, 0), (500, 50000), (500.0, 50000), (954.05, 95405),
    ("18457.00", 1845700), ("3,35,350.00", 33535000), ("₹ 1,000.50", 100050), ("INR 45.00", 4500),
    ("171703.170 CR", 17170317), ("1,000.00 DR", -100000), ("1,234.50(Dr)", -123450), ("99999.99(Cr)", 9999999), ("-250.5", -25050), (Decimal("12.34"), 1234),
])
def test_to_paise(v, paise):
    assert to_paise(v) == paise


def test_float_artifacts_are_rejected():
    with pytest.raises(MoneyError):
        to_paise(0.1 + 0.2)


@pytest.mark.parametrize("bad", ["1.005", "abc", "12.3.4", True])
def test_to_paise_rejects(bad):
    with pytest.raises(MoneyError):
        to_paise(bad)


def test_three_decimals_ok_when_third_is_zero():
    assert to_paise("294620.170") == 29462017


@pytest.mark.parametrize("p,s", [(0, "0.00"), (5, "0.05"), (99999, "999.99"), (100000, "1,000.00"),
                                 (33535000, "3,35,350.00"), (-12345678, "-1,23,456.78")])
def test_fmt(p, s):
    assert fmt(p) == s


@pytest.mark.parametrize("p,s", [(0, "0.00"), (5, "0.05"), (100000, "1000.00"), (33535000, "335350.00"),
                                 (-12345678, "-123456.78"), (-5, "-0.05")])
def test_plain_has_no_grouping_so_a_spreadsheet_reads_it_as_a_number(p, s):
    assert plain(p) == s
    assert to_paise(s) == p  # and it round-trips


def test_an_amount_at_the_ceiling_is_read_and_one_paisa_over_is_refused():
    assert to_paise("99,99,99,99,999.99") == 9_999_999_999_999
    assert to_paise("1,00,00,00,00,000.00") == 10_000_000_000_000
    with pytest.raises(MoneyError):
        to_paise("1,00,00,00,00,000.01")


@pytest.mark.parametrize("huge", ["9" * 400, "9" * 25 + ".00", 10**30, 1e300, float("inf"), float("-inf"), Decimal("1E+40")])
def test_an_amount_past_any_account_is_refused_not_an_overflow(huge):
    with pytest.raises(MoneyError):
        to_paise(huge)
