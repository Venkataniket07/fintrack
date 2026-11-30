"""Evaluating conditions and rulesets over facts: first match by priority, refunds, confirmed transfers, manual rows."""

import itertools
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.narration import parse
from app.rules.dsl import directions, parse_condition
from app.rules.engine import SELF_TRANSFER, Decision, compile_rules, evaluate
from app.rules.facts import Facts, build_facts
from app.rules.ruleset import RuleSet


def facts(**kw: Any) -> Facts:
    base: dict[str, Any] = {"subject": "swiggy swiggy", "narration": "swiggy swiggy order", "payee": "swiggy",
                            "amount": 25000, "direction": "debit", "account": 1, "channel": "UPI",
                            "date": "2026-04-05"}
    return Facts(**{**base, **kw})


def leaf(field: str, op: str, value: Any) -> dict[str, Any]:
    return {"op": op, "field": field, "value": value}


def test_text_operators_compare_whole_words_in_the_normalised_text() -> None:
    f = facts(subject="swiggy instamart", narration="paid to swiggy instamart")
    for cond, want in [
        (leaf("subject", "contains_word", "swiggy"), True),
        (leaf("subject", "contains_word", "swig"), False),  # a part of a word is not a word
        (leaf("subject", "contains_word", "mart"), False),
        (leaf("subject", "contains_phrase", "swiggy instamart"), True),
        (leaf("subject", "contains_phrase", "instamart swiggy"), False),
        (leaf("narration", "contains_phrase", "to swiggy"), True),
        (leaf("subject", "equals", "swiggy instamart"), True),
        (leaf("subject", "equals", "swiggy"), False),
        (leaf("subject", "starts_with", "swig"), True),
        (leaf("subject", "starts_with", "insta"), False),
        ({"op": "in", "field": "subject", "values": ["zomato", "swiggy instamart"]}, True),
        ({"op": "in", "field": "subject", "values": ["zomato"]}, False),
        (leaf("payee", "contains_word", "swiggy"), True),
    ]:
        assert evaluate(parse_condition(cond), f) is want, cond


@pytest.mark.parametrize("narration, brand", [
    ("UPI-ZOMATOLIMITED-zomatolimited@ybl-HDFC0000001-428157026989-PAYMENT", "ZOMATO"),
    ("NEFT CR-TEST0000001-IBPSBILLDESK-SALARY", "BILLDESK"),
])
def test_substring_matches_concatenated_merchant_text(narration: str, brand: str) -> None:
    f = build_facts(parse(narration), "debit", 25000, 1, "2026-04-05")
    for field in ("subject", "narration", "payee"):
        assert evaluate(parse_condition(leaf(field, "contains_substr", brand)), f)
        assert not evaluate(parse_condition(leaf(field, "contains_word", brand)), f)


def test_any_groups_substrings_with_whole_words_and_phrases() -> None:
    c = parse_condition({"op": "any", "items": [
        leaf("payee", "contains_substr", "zomato"),
        leaf("payee", "contains_substr", "swiggy"),
        leaf("payee", "contains_word", "uber"),
        leaf("payee", "contains_phrase", "pizza hut"),
    ]})
    for payee in ("zomatolimited", "swiggyltd", "uber", "pizza hut online"):
        assert evaluate(c, facts(payee=payee))
    for payee in (None, "uberltd", "pizza hutonline", "other"):
        assert not evaluate(c, facts(payee=payee))


def test_a_word_at_either_end_of_the_text_matches() -> None:
    f = facts(subject="swiggy")
    assert evaluate(parse_condition(leaf("subject", "contains_word", "swiggy")), f)
    assert evaluate(parse_condition(leaf("subject", "contains_phrase", "swiggy")), f)


def test_number_date_and_enum_operators() -> None:
    f = facts(amount=100, date="2026-04-05", account=2, channel="NEFT", direction="credit")
    for cond, want in [
        (leaf("amount", "gt", 99), True), (leaf("amount", "gt", 100), False),
        (leaf("amount", "gte", 100), True), (leaf("amount", "lt", 100), False), (leaf("amount", "lte", 100), True),
        (leaf("amount", "equals", 100), True),
        ({"op": "between", "field": "amount", "low": 100, "high": 100}, True),
        ({"op": "between", "field": "amount", "low": 101, "high": 200}, False),
        ({"op": "in", "field": "amount", "values": [1, 100]}, True),
        (leaf("date", "gte", "2026-04-05"), True), (leaf("date", "gt", "2026-04-05"), False),
        (leaf("date", "lt", "2026-04-06"), True),
        ({"op": "between", "field": "date", "low": "2026-04-01", "high": "2026-04-05"}, True),
        (leaf("account", "equals", 2), True), ({"op": "in", "field": "account", "values": [1, 3]}, False),
        (leaf("channel", "equals", "NEFT"), True), ({"op": "in", "field": "channel", "values": ["UPI", "NEFT"]}, True),
        (leaf("direction", "equals", "credit"), True), (leaf("direction", "equals", "debit"), False),
    ]:
        assert evaluate(parse_condition(cond), f) is want, cond


@given(st.integers(0, 1000), st.integers(0, 1000), st.integers(0, 1000))
def test_between_is_inclusive_at_both_ends(x: int, a: int, b: int) -> None:
    lo, hi = sorted((a, b))
    f = facts(amount=x)
    got = evaluate(parse_condition({"op": "between", "field": "amount", "low": lo, "high": hi}), f)
    assert got is (lo <= x <= hi)
    assert got is (evaluate(parse_condition(leaf("amount", "gte", lo)), f)
                   and evaluate(parse_condition(leaf("amount", "lte", hi)), f))


def test_a_missing_value_satisfies_no_positive_test_and_not_flips_that() -> None:
    f = facts(payee=None, channel=None)
    assert not evaluate(parse_condition(leaf("payee", "equals", "swiggy")), f)
    assert not evaluate(parse_condition(leaf("payee", "contains_word", "swiggy")), f)
    assert not evaluate(parse_condition(leaf("payee", "contains_substr", "swiggy")), f)
    assert not evaluate(parse_condition(leaf("channel", "equals", "UPI")), f)
    assert not evaluate(parse_condition({"op": "in", "field": "channel", "values": ["UPI"]}), f)
    assert evaluate(parse_condition({"op": "not", "item": leaf("channel", "equals", "UPI")}), f)


def test_all_any_not() -> None:
    t, no = leaf("direction", "equals", "debit"), leaf("direction", "equals", "credit")
    f = facts()
    assert evaluate(parse_condition({"op": "all", "items": [t, t]}), f)
    assert not evaluate(parse_condition({"op": "all", "items": [t, no]}), f)
    assert evaluate(parse_condition({"op": "any", "items": [no, t]}), f)
    assert not evaluate(parse_condition({"op": "any", "items": [no, no]}), f)
    assert evaluate(parse_condition({"op": "not", "item": no}), f)
    assert not evaluate(parse_condition({"op": "not", "item": {"op": "not", "item": no}}), f)


# a reference evaluator written apart from the engine, over the raw tree

_WORDS = ("swiggy", "zomato", "rent", "salary")
_LEAVES = st.one_of(
    st.builds(lambda d: leaf("direction", "equals", d), st.sampled_from(("debit", "credit"))),
    st.builds(lambda c: leaf("channel", "equals", c), st.sampled_from(("UPI", "ATM", "NEFT"))),
    st.builds(lambda w: leaf("subject", "contains_word", w), st.sampled_from(_WORDS)),
    st.builds(lambda w: leaf("subject", "starts_with", w[:3]), st.sampled_from(_WORDS)),
    st.builds(lambda op, v: leaf("amount", op, v), st.sampled_from(("gt", "gte", "lt", "lte", "equals")), st.integers(0, 300)),
    st.builds(lambda a, b: {"op": "between", "field": "amount", "low": min(a, b), "high": max(a, b)},
              st.integers(0, 300), st.integers(0, 300)),
)


def _depth(t: dict[str, Any]) -> int:
    kids = t.get("items") or ([t["item"]] if "item" in t else [])
    return 1 + max((_depth(k) for k in kids), default=0)


_TREES = st.recursive(_LEAVES, lambda kids: st.one_of(
    st.builds(lambda xs: {"op": "all", "items": xs}, st.lists(kids, min_size=1, max_size=3)),
    st.builds(lambda xs: {"op": "any", "items": xs}, st.lists(kids, min_size=1, max_size=3)),
    st.builds(lambda x: {"op": "not", "item": x}, kids)), max_leaves=8).filter(lambda t: _depth(t) <= 6)
_FACTS = st.builds(
    lambda d, c, ws, a: facts(direction=d, channel=c, subject=" ".join(ws), narration=" ".join(ws), amount=a),
    st.sampled_from(("debit", "credit")), st.sampled_from((None, "UPI", "ATM", "NEFT")),
    st.lists(st.sampled_from(_WORDS + ("other",)), max_size=3), st.integers(0, 300))


def reference(c: dict[str, Any], f: Facts) -> bool:
    op = c["op"]
    if op == "all":
        return all(reference(i, f) for i in c["items"])
    if op == "any":
        return any(reference(i, f) for i in c["items"])
    if op == "not":
        return not reference(c["item"], f)
    got = {"direction": f.direction, "channel": f.channel, "subject": f.subject, "amount": f.amount}[c["field"]]
    if op == "between":
        return c["low"] <= got <= c["high"]
    if got is None:
        return False
    v = c["value"]
    return {"equals": lambda: got == v, "gt": lambda: got > v, "gte": lambda: got >= v, "lt": lambda: got < v,
            "lte": lambda: got <= v, "contains_word": lambda: v in got.split(),
            "starts_with": lambda: got.startswith(v)}[op]()


@settings(max_examples=300, deadline=None)
@given(_TREES, _FACTS)
def test_the_engine_agrees_with_a_reference_evaluator(tree: dict[str, Any], f: Facts) -> None:
    assert evaluate(parse_condition(tree), f) is reference(tree, f)


@settings(max_examples=300, deadline=None)
@given(_TREES, _FACTS)
def test_a_condition_is_never_true_on_a_direction_it_says_it_cannot_be(tree: dict[str, Any], f: Facts) -> None:
    cond = parse_condition(tree)
    if evaluate(cond, f):
        assert f.direction in directions(cond)


@settings(max_examples=200, deadline=None)
@given(_TREES, _FACTS)
def test_not_not_is_the_same_condition(tree: dict[str, Any], f: Facts) -> None:
    twice = parse_condition({"op": "not", "item": {"op": "not", "item": tree}})
    assert evaluate(twice, f) is evaluate(parse_condition(tree), f)


# rulesets


def cat(key: str, kind: str = "expense") -> dict[str, Any]:
    return {"key": key, "label": key.title(), "kind": kind}


def rule(ref: str, priority: int, category: str, when: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {"ref": ref, "priority": priority, "category": category, "when": when, **kw}


def engine(rules: list[dict[str, Any]], categories: list[dict[str, Any]] | None = None, refund: str | None = "refund"):
    cats = categories or [cat("food"), cat("shopping"), cat("fund_transfers", "transfer"), cat("self_transfer", "transfer"),
                          cat("salary", "income"), cat("refund", "income")]
    return compile_rules(RuleSet.model_validate({"categories": cats, "rules": rules, "refund_category": refund}))


SWIGGY = leaf("subject", "contains_word", "swiggy")
DEBIT = leaf("direction", "equals", "debit")


def test_first_match_by_priority_wins_whatever_order_the_rules_are_listed_in() -> None:
    rules = [rule("a", 10, "food", SWIGGY), rule("b", 20, "shopping", SWIGGY), rule("c", 30, "salary", SWIGGY)]
    for perm in itertools.permutations(rules):
        assert engine(list(perm)).classify(facts()) == Decision("food", "rule", "a", "rule")


@given(st.permutations(range(4)))
def test_priority_decides_not_position(order: list[int]) -> None:
    prios = [order[i] * 10 + 10 for i in range(4)]
    rules = [rule(f"r{i}", prios[i], ("food", "shopping", "salary", "refund")[i], SWIGGY) for i in range(4)]
    winner = min(range(4), key=lambda i: prios[i])
    assert engine(rules).classify(facts()).rule == f"r{winner}"


def test_no_match_is_none() -> None:
    assert engine([rule("a", 10, "food", leaf("subject", "contains_word", "zomato"))]).classify(facts()) == \
        Decision(None, "none", None, "none")
    assert engine([]).classify(facts()) == Decision(None, "none", None, "none")


def test_a_direction_condition_keeps_a_rule_to_its_side() -> None:
    e = engine([rule("a", 10, "food", {"op": "all", "items": [DEBIT, SWIGGY]})], refund=None)
    assert e.classify(facts(direction="debit")).key == "food"
    assert e.classify(facts(direction="credit")).key is None


def test_a_rule_with_no_direction_condition_takes_both_sides() -> None:
    e = engine([rule("a", 10, "food", SWIGGY)])
    assert e.classify(facts(direction="credit")).key == "food"


# refund fallback

EXPENSE_WORD = rule("food", 10, "food", {"op": "all", "items": [DEBIT, SWIGGY]}, refund_eligible=True)


def test_a_credit_matching_an_eligible_expense_rule_as_a_debit_is_a_refund() -> None:
    e = engine([EXPENSE_WORD])
    assert e.classify(facts(direction="credit")) == Decision("refund", "rule", "food", "refund")
    assert e.classify(facts(direction="debit")).key == "food"


def test_a_rule_that_is_not_eligible_gives_no_refund() -> None:
    plain = {**EXPENSE_WORD, "refund_eligible": False}
    assert engine([plain]).classify(facts(direction="credit")) == Decision(None, "none", None, "none")


def test_the_refund_fallback_only_runs_when_no_rule_took_the_credit() -> None:
    pay = rule("pay", 5, "salary", {"op": "all", "items": [leaf("direction", "equals", "credit"), SWIGGY]})
    assert engine([pay, EXPENSE_WORD]).classify(facts(direction="credit")).key == "salary"


def test_the_refund_fallback_needs_a_refund_category() -> None:
    assert engine([EXPENSE_WORD], refund=None).classify(facts(direction="credit")).key is None


def test_the_fallback_judges_the_rest_of_the_rule_as_it_is() -> None:
    by_channel = rule("c", 10, "food", {"op": "all", "items": [DEBIT, leaf("channel", "equals", "ATM")]},
                      refund_eligible=True)
    e = engine([by_channel])
    assert e.classify(facts(direction="credit", channel="ATM")).key == "refund"
    assert e.classify(facts(direction="credit", channel="UPI")).key is None
    big = rule("c", 10, "food", {"op": "all", "items": [DEBIT, leaf("amount", "gte", 1000)]}, refund_eligible=True)
    assert engine([big]).classify(facts(direction="credit", amount=999)).key is None
    assert engine([big]).classify(facts(direction="credit", amount=1000)).key == "refund"


# confirmed transfers


def test_a_confirmed_transfer_leg_takes_self_transfer_over_nothing_or_fund_transfers_only() -> None:
    e = engine([rule("ft", 10, "fund_transfers", leaf("channel", "equals", "UPI")),
                rule("f", 20, "food", leaf("subject", "contains_word", "other"))])
    assert e.confirmed_transfer_category(None) == SELF_TRANSFER
    assert e.confirmed_transfer_category("fund_transfers") == SELF_TRANSFER
    assert e.confirmed_transfer_category("food") == "food"  # a more specific rule is kept
    got = e.propose(facts(), None, "none", confirmed_transfer=True)
    assert got == Decision(SELF_TRANSFER, "rule", None, "confirmed_transfer")
    assert e.propose(facts(subject="x", narration="x", channel=None), None, "none", confirmed_transfer=True) \
        == Decision(SELF_TRANSFER, "rule", None, "confirmed_transfer")
    assert e.propose(facts(subject="other", channel=None), None, "none", confirmed_transfer=True)         == Decision("food", "rule", "f", "rule")


def test_a_ruleset_without_self_transfer_leaves_a_confirmed_leg_as_the_rules_say() -> None:
    e = engine([rule("ft", 10, "fund_transfers", leaf("channel", "equals", "UPI"))],
               [cat("fund_transfers", "transfer"), cat("refund", "income")])
    assert e.confirmed_transfer_category("fund_transfers") == "fund_transfers"
    assert e.propose(facts(), "fund_transfers", "rule", confirmed_transfer=True) is None


# proposals


def test_a_manual_row_is_never_proposed_a_change() -> None:
    e = engine([rule("a", 10, "food", SWIGGY)])
    for key in (None, "salary", "food", "not_a_category"):
        assert e.propose(facts(), key, "manual") is None
        assert e.propose(facts(), key, "manual", confirmed_transfer=True) is None


@given(_TREES, _FACTS, st.sampled_from((None, "food", "salary", "gone")), st.booleans())
def test_no_tree_proposes_over_a_manual_row(tree: dict[str, Any], f: Facts, key: str | None, confirmed: bool) -> None:
    assert engine([rule("a", 10, "food", tree)]).propose(f, key, "manual", confirmed_transfer=confirmed) is None


def test_a_row_that_already_has_the_result_gets_no_proposal() -> None:
    e = engine([rule("a", 10, "food", SWIGGY)])
    assert e.propose(facts(), "food", "rule") is None
    assert e.propose(facts(), None, "none") == Decision("food", "rule", "a", "rule")
    assert e.propose(facts(), "shopping", "rule") == Decision("food", "rule", "a", "rule")


def test_a_rule_row_whose_rule_no_longer_matches_goes_back_to_none() -> None:
    e = engine([rule("a", 10, "food", leaf("subject", "contains_word", "zomato"))])
    assert e.propose(facts(), "food", "rule") == Decision(None, "none", None, "none")


@pytest.mark.parametrize("bad", ["rule ", "manual-ish", ""])
def test_an_unknown_source_is_refused(bad: str) -> None:
    with pytest.raises(ValueError, match="source"):
        engine([]).propose(facts(), None, bad)
