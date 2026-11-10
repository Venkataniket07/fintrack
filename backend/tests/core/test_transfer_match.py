"""Transfer matching: scoring, the evidence rule, one-to-one pairing and the SBI sweep. Invented data."""

from datetime import date, timedelta

import pytest

from app import transfer_match as tm
from app.narration import Narration
from app.transfer_match import (
    Identity, Leg, candidate, cash_reason, find_pairs, is_cash_in, is_cash_out, is_sweep, near_misses, pair_score, reasons_for,
    sweep_reason,
)

ME = Identity(names=frozenset({"test owner name"}), vpas=frozenset({"testowner@testbank"}))
NOBODY = Identity(names=frozenset(), vpas=frozenset())
OWN_NAME_NARR = "IMPS-400000000001-TEST OWNER NAME-TESTBANK-XXXXXXXX0002-TRANSFER"
STRANGER_NARR = "IMPS-400000000002-SOMEONE ELSE-TESTBANK-XXXXXXXX0003-TRANSFER"


def leg(i: int, account: int, direction: str, date: str = "2026-03-10", amount: int = 250_000,
        narration: str = STRANGER_NARR, channel: str | None = "IMPS", number: str | None = None) -> Leg:
    return Leg(i, account, direction, date, amount, narration, channel, number)


def debit(i: int = 1, date: str = "2026-03-10", amount: int = 250_000, narration: str = STRANGER_NARR,
          channel: str | None = "IMPS", number: str | None = None) -> Leg:
    return leg(i, 1, "debit", date, amount, narration, channel, number)


def credit(i: int = 2, date: str = "2026-03-10", amount: int = 250_000, narration: str = STRANGER_NARR,
           channel: str | None = "IMPS", number: str | None = None) -> Leg:
    return leg(i, 2, "credit", date, amount, narration, channel, number)


# The evidence rule: own name, own VPA or the other account's number.
def test_amount_and_date_alone_are_not_enough() -> None:
    assert candidate(debit(), credit(), ME) is None


def test_own_name_on_the_debit_narration_is_evidence() -> None:
    m = candidate(debit(narration=OWN_NAME_NARR), credit(), ME)
    assert m is not None and any(r.code == "own_name" for r in m.reasons)


def test_own_name_on_the_credit_narration_is_evidence() -> None:
    assert candidate(debit(), credit(narration=OWN_NAME_NARR), ME) is not None


def test_a_name_that_is_not_confirmed_is_not_evidence() -> None:
    assert candidate(debit(narration=OWN_NAME_NARR), credit(), NOBODY) is None


def test_own_vpa_is_evidence() -> None:
    narr = "UPI-SOMEONE-TESTOWNER@TESTBANK-TESTBANK0000001-400000000003-NA"
    m = candidate(debit(narration=narr, channel="UPI"), credit(channel="UPI"), ME)
    assert m is not None and any(r.code == "own_vpa" for r in m.reasons)


def test_a_name_inside_a_longer_narration_text_counts_when_it_has_two_words() -> None:
    narr = "NEFT*TESTBANK*400000000004*TEST OWNER NAME SELF*"
    assert candidate(debit(narration=narr, channel="NEFT"), credit(channel="NEFT"), ME) is not None


def test_a_one_word_alias_needs_the_whole_name_field() -> None:
    one = Identity(frozenset({"raj"}), frozenset())
    assert candidate(debit(narration="IMPS-400000000005-RAJ STORES-TESTBANK-XXXXXXXX0009-X"), credit(), one) is None
    assert candidate(debit(narration="IMPS-400000000005-RAJ-TESTBANK-XXXXXXXX0009-X"), credit(), one) is not None


def test_the_other_accounts_number_in_the_narration_is_evidence() -> None:
    m = candidate(debit(narration=STRANGER_NARR.replace("XXXXXXXX0003", "XXXXXXXX0002")),
                  credit(number="XXXXXXXXXX0002"), NOBODY)
    assert m is not None and any(r.code == "own_account" for r in m.reasons)


def test_a_different_account_number_is_not_evidence() -> None:
    assert candidate(debit(), credit(number="XXXXXXXXXX0009"), NOBODY) is None


def test_the_amount_must_be_equal() -> None:
    assert candidate(debit(narration=OWN_NAME_NARR), credit(amount=250_001), ME) is None


def test_the_accounts_must_differ() -> None:
    assert candidate(debit(narration=OWN_NAME_NARR), leg(2, 1, "credit"), ME) is None


def test_the_sides_must_be_a_debit_and_a_credit() -> None:
    assert candidate(debit(narration=OWN_NAME_NARR), leg(2, 2, "debit"), ME) is None
    assert candidate(leg(1, 1, "credit", narration=OWN_NAME_NARR), credit(), ME) is None


def test_three_days_apart_is_allowed_and_four_is_not() -> None:
    assert candidate(debit(narration=OWN_NAME_NARR), credit(date="2026-03-13"), ME) is not None
    assert candidate(debit(narration=OWN_NAME_NARR), credit(date="2026-03-14"), ME) is None
    assert candidate(debit(narration=OWN_NAME_NARR), credit(date="2026-03-07"), ME) is not None
    assert candidate(debit(narration=OWN_NAME_NARR), credit(date="2026-03-06"), ME) is None


def test_cash_and_card_channels_never_pair_account_to_account() -> None:
    for ch in ("ATM", "CDM", "CASH", "POS"):
        assert candidate(debit(narration=OWN_NAME_NARR, channel=ch), credit(), ME) is None
        assert candidate(debit(narration=OWN_NAME_NARR), credit(channel=ch), ME) is None


def test_a_closer_date_scores_higher() -> None:
    scores = [candidate(debit(narration=OWN_NAME_NARR), credit(date=d), ME) for d in
              ("2026-03-10", "2026-03-11", "2026-03-12", "2026-03-13")]
    values = [m.score for m in scores if m is not None]
    assert len(values) == 4 and values == sorted(values, reverse=True) and len(set(values)) == 4


def test_evidence_on_both_legs_scores_higher_than_on_one() -> None:
    one = candidate(debit(narration=OWN_NAME_NARR), credit(), ME)
    both = candidate(debit(narration=OWN_NAME_NARR), credit(narration=OWN_NAME_NARR), ME)
    assert one is not None and both is not None and both.score > one.score


def test_the_same_channel_scores_a_little_higher() -> None:
    same = candidate(debit(narration=OWN_NAME_NARR), credit(channel="IMPS"), ME)
    other = candidate(debit(narration=OWN_NAME_NARR), credit(channel="NEFT"), ME)
    assert same is not None and other is not None and same.score > other.score


def test_the_score_stays_within_0_to_100() -> None:
    m = candidate(debit(narration=OWN_NAME_NARR, number="XXXXXXXXXX0001"),
                  credit(narration=OWN_NAME_NARR.replace("0002", "0001"), number="XXXXXXXXXX0002"), ME)
    assert m is not None and 0 <= m.score <= 100


def test_every_reason_has_text_and_names_no_party() -> None:
    m = candidate(debit(narration=OWN_NAME_NARR), credit(), ME)
    assert m is not None and all(r.text for r in m.reasons)
    assert not any("test owner" in r.text.lower() for r in m.reasons)


def test_reasons_for_a_manual_pair_without_evidence_are_still_listed() -> None:
    rs = reasons_for(debit(), credit(date="2026-03-20"), ME)
    assert [r.code for r in rs][:1] == ["amount"] and any(r.code == "date" for r in rs)


def test_each_row_is_used_once() -> None:
    d = [debit(1, narration=OWN_NAME_NARR), leg(3, 1, "debit", narration=OWN_NAME_NARR)]
    c = [credit(2)]
    pairs = find_pairs(d, c, ME, set())
    assert len(pairs) == 1


def test_the_closer_date_wins_and_both_rows_note_the_rival() -> None:
    d = [debit(1, narration=OWN_NAME_NARR, date="2026-03-10")]
    c = [credit(2, date="2026-03-12"), credit(3, date="2026-03-10")]
    (m,) = find_pairs(d, c, ME, set())
    assert (m.debit_id, m.credit_id) == (1, 3) and any(r.code == "rivals" for r in m.reasons)


def test_a_tie_goes_to_the_lower_ids() -> None:
    d = [debit(1, narration=OWN_NAME_NARR)]
    c = [credit(5), credit(4)]
    (m,) = find_pairs(d, c, ME, set())
    assert m.credit_id == 4


def test_a_rival_lowers_the_score() -> None:
    alone = find_pairs([debit(1, narration=OWN_NAME_NARR)], [credit(2)], ME, set())[0]
    rival = find_pairs([debit(1, narration=OWN_NAME_NARR)], [credit(2), credit(3)], ME, set())[0]
    assert rival.score < alone.score


def test_a_rejected_pair_is_never_offered_again() -> None:
    d = [debit(1, narration=OWN_NAME_NARR)]
    c = [credit(2)]
    assert find_pairs(d, c, ME, {(1, 2)}) == []
    assert len(find_pairs(d, c, ME, {(2, 1)})) == 1  # the pair is (debit, credit), not symmetric


def test_a_rejected_pair_leaves_the_other_candidate_free() -> None:
    d = [debit(1, narration=OWN_NAME_NARR)]
    (m,) = find_pairs(d, [credit(2), credit(3)], ME, {(1, 2)})
    assert (m.debit_id, m.credit_id) == (1, 3)


def test_different_amounts_do_not_pair() -> None:
    d = [debit(1, narration=OWN_NAME_NARR, amount=100)]
    assert find_pairs(d, [credit(2, amount=101)], ME, set()) == []


def test_pairing_is_the_same_whatever_the_input_order() -> None:
    d = [debit(1, narration=OWN_NAME_NARR), leg(3, 1, "debit", narration=OWN_NAME_NARR, date="2026-03-11")]
    c = [credit(2), leg(4, 2, "credit", date="2026-03-11")]
    a = {(m.debit_id, m.credit_id) for m in find_pairs(d, c, ME, set())}
    b = {(m.debit_id, m.credit_id) for m in find_pairs(d[::-1], c[::-1], ME, set())}
    assert a == b == {(1, 2), (3, 4)}


SWEEP = "SWEEP TFR DR   00000001 TO 00001 TESTBR"


def test_a_sweep_debit_is_a_sweep() -> None:
    assert is_sweep(leg(1, 1, "debit", narration=SWEEP, channel=None))
    assert is_sweep(leg(1, 1, "debit", narration="sweep  tfr dr 123", channel=None))


def test_a_sweep_credit_is_not_one_because_no_reverse_sweep_label_is_known() -> None:
    assert not is_sweep(leg(1, 1, "credit", narration="SWEEP TFR CR 00000001", channel=None))
    assert not is_sweep(leg(1, 1, "credit", narration=SWEEP, channel=None))


def test_dep_tfr_is_not_money_from_the_deposit() -> None:
    assert not is_sweep(leg(1, 1, "credit", narration="DEP TFR UPI/CR/400000000006/SOMEONE", channel="UPI"))
    assert not is_sweep(leg(1, 1, "debit", narration="WDL TFR UPI/DR/400000000007/SOMEONE", channel="UPI"))


def test_other_text_around_sweep_does_not_count() -> None:
    assert not is_sweep(leg(1, 1, "debit", narration="MYSWEEP TFR DRAW", channel=None))


def test_a_sweep_reason_has_text_and_no_amount() -> None:
    r = sweep_reason()
    assert r.code == "sweep" and r.text and not any(ch.isdigit() for ch in r.text)


def test_an_atm_debit_is_cash_out() -> None:
    assert is_cash_out(leg(1, 1, "debit", narration="ATM WDL 400000000001 TESTBR", channel="ATM"))


def test_an_atm_credit_is_not_cash_out() -> None:
    assert not is_cash_out(leg(1, 1, "credit", narration="ATM REVERSAL", channel="ATM"))


def test_only_the_atm_rail_is_cash_out() -> None:
    for channel in ("POS", "UPI", "CDM", "CASH", None):
        assert not is_cash_out(leg(1, 1, "debit", channel=channel))


def test_a_cdm_or_counter_credit_is_cash_in() -> None:
    assert is_cash_in(leg(1, 1, "credit", narration="CSH DEP (CDM) TESTBR", channel="CDM"))
    assert is_cash_in(leg(1, 1, "credit", narration="CASH DEP TESTBR", channel="CASH"))


def test_a_cash_debit_or_another_rail_is_not_cash_in() -> None:
    assert not is_cash_in(leg(1, 1, "debit", channel="CDM"))
    for channel in ("ATM", "POS", "UPI", "IMPS", None):
        assert not is_cash_in(leg(1, 1, "credit", channel=channel))


def test_a_cash_reason_has_text_and_no_amount() -> None:
    for out in (True, False):
        r = cash_reason(out)
        assert r.code == "cash" and r.text and not any(ch.isdigit() for ch in r.text)
    assert cash_reason(True).text != cash_reason(False).text


def test_atm_and_cdm_rows_still_never_pair_bank_to_bank() -> None:
    assert candidate(debit(narration=OWN_NAME_NARR, channel="ATM"), credit(), ME) is None
    assert candidate(debit(), credit(narration=OWN_NAME_NARR, channel="CDM"), ME) is None


# Only rows inside the 3-day window are compared, and a narration is read once.
def test_only_rows_in_the_date_window_are_compared(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = 0
    real = tm.candidate

    def counting(d: Leg, c: Leg, ident: Identity) -> tm.Match | None:
        nonlocal calls
        calls += 1
        return real(d, c, ident)

    monkeypatch.setattr(tm, "candidate", counting)
    n = 1500
    days = [date(2026, 1, 1) + timedelta(days=i % 365) for i in range(n)]
    debits = [leg(i, 1, "debit", days[i].isoformat(), 100_000, OWN_NAME_NARR) for i in range(n)]
    credits = [leg(n + i, 2, "credit", days[i].isoformat(), 100_000) for i in range(n)]
    pairs = find_pairs(debits, credits, ME, set())
    assert len(pairs) > 0
    assert calls < 60 * n  # each debit meets the ~30 credits in its window; every pair would be 2,250,000


def test_the_window_edges_are_still_found_when_rows_are_many() -> None:
    d = [debit(1, narration=OWN_NAME_NARR, date="2026-03-10")]
    c = [credit(100 + i, date=f"2026-02-{(i % 28) + 1:02d}") for i in range(200)]
    c += [credit(2, date="2026-03-13"), credit(3, date="2026-03-14")]
    (m,) = find_pairs(d, c, ME, set())
    assert m.credit_id == 2  # day 3 is in, day 4 is out


def test_a_row_with_an_impossible_date_is_skipped_not_fatal() -> None:
    d = [debit(1, narration=OWN_NAME_NARR, date="2026-13-45"), debit(3, narration=OWN_NAME_NARR)]
    c = [credit(2, date="2026-03-10")]
    (m,) = find_pairs(d, c, ME, set())
    assert (m.debit_id, m.credit_id) == (3, 2)
    assert find_pairs(d[:1], [credit(2, date="2026-02-30")], ME, set()) == []


def test_a_narration_is_parsed_once_however_many_pairs_it_is_in(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    real = tm.parse

    def counting(narration: str) -> Narration:
        seen.append(narration)
        return real(narration)

    tm.parse_cached.cache_clear()
    monkeypatch.setattr(tm, "parse", counting)
    d = [debit(1, narration=OWN_NAME_NARR)]
    c = [credit(10 + i, narration=STRANGER_NARR) for i in range(50)]
    find_pairs(d, c, ME, set())
    assert sorted(seen) == sorted({OWN_NAME_NARR, STRANGER_NARR})
    tm.parse_cached.cache_clear()


def test_rows_with_nothing_that_could_be_evidence_are_never_compared(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a name, a VPA of the user's or an account number on either row, a pair cannot qualify."""
    calls = 0
    real = tm.candidate

    def counting(d: Leg, c: Leg, ident: Identity) -> tm.Match | None:
        nonlocal calls
        calls += 1
        return real(d, c, ident)

    monkeypatch.setattr(tm, "candidate", counting)
    plain = "UPI-SOME SHOP-SOMESHOP@YBL-NA"
    debits = [leg(i, 1, "debit", "2026-03-10", 100_000, plain) for i in range(300)]
    credits = [leg(1000 + i, 2, "credit", "2026-03-10", 100_000, plain) for i in range(300)]
    assert find_pairs(debits, credits, ME, set()) == []
    assert calls == 0


def test_a_row_that_names_the_user_is_compared_with_every_row_in_its_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """The evidence may be on either side: a plain debit pairs with a credit that names the user."""
    plain = "UPI-SOME SHOP-SOMESHOP@YBL-NA"
    debits = [leg(i, 1, "debit", "2026-03-10", 100_000, plain) for i in range(20)]
    credits = [leg(1000, 2, "credit", "2026-03-11", 100_000, OWN_NAME_NARR)]
    (m,) = find_pairs(debits, credits, ME, set())
    assert m.credit_id == 1000 and m.debit_id == 0 and any(r.code == "rivals" for r in m.reasons)
    debits = [leg(1000, 1, "debit", "2026-03-10", 100_000, OWN_NAME_NARR)]
    credits = [leg(i, 2, "credit", "2026-03-11", 100_000, plain) for i in range(20)]
    (m,) = find_pairs(debits, credits, ME, set())
    assert m.debit_id == 1000 and m.credit_id == 0

def test_a_pair_with_no_evidence_is_a_near_miss() -> None:
    d, c = debit(), credit()
    assert near_misses([d], [c], ME, set()) == [(d, c)]


def test_a_near_miss_scores_what_the_amount_the_day_and_the_channel_give_and_nothing_for_evidence() -> None:
    assert pair_score(debit(), credit(), ME) == 60
    assert pair_score(debit(), credit(channel="NEFT"), ME) == 55
    assert pair_score(debit(), credit(date="2026-03-12"), ME) == 45


def test_a_pair_with_evidence_is_not_a_near_miss() -> None:
    assert near_misses([debit(narration=OWN_NAME_NARR)], [credit()], ME, set()) == []


@pytest.mark.parametrize("d, c", [
    (debit(amount=250_100), credit()),
    (debit(date="2026-03-14"), credit()),
    (debit(channel="ATM"), credit()),
    (debit(), credit(channel="CDM")),
])
def test_a_pair_that_breaks_another_rule_is_not_a_near_miss(d: Leg, c: Leg) -> None:
    assert near_misses([d], [c], ME, set()) == []


def test_two_rows_in_one_account_are_not_a_near_miss() -> None:
    assert near_misses([debit()], [leg(2, 1, "credit")], ME, set()) == []


def test_a_pair_you_rejected_is_not_a_near_miss() -> None:
    assert near_misses([debit()], [credit()], ME, {(1, 2)}) == []


def test_a_row_with_several_partners_gives_one_pair_each_in_id_order() -> None:
    d, c1, c2 = debit(), credit(2), credit(3, date="2026-03-12")
    assert near_misses([d], [c2, c1], ME, set()) == [(d, c1), (d, c2)]
