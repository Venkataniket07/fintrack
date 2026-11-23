"""The rule language: what a condition or a ruleset may say, and what is refused before anything runs."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.rules.dsl import MAX_DEPTH, MAX_ITEMS, MAX_NODES, AllOf, Between, Compare, NotOf, OneOf, directions, parse_condition
from app.rules.ruleset import Rule, RuleCategory, RuleSet


def leaf(field: str, op: str, value: Any) -> dict[str, Any]:
    return {"op": op, "field": field, "value": value}


VALID: list[dict[str, Any]] = [
    leaf("subject", "contains_word", "swiggy"),
    leaf("subject", "contains_phrase", "pizza hut"),
    leaf("narration", "contains_phrase", "salary credit"),
    leaf("narration", "starts_with", "int pd"),
    leaf("payee", "equals", "acme corp"),
    {"op": "in", "field": "payee", "values": ["acme corp", "globex"]},
    leaf("channel", "equals", "UPI"),
    {"op": "in", "field": "channel", "values": ["NEFT", "RTGS"]},
    leaf("direction", "equals", "debit"),
    {"op": "in", "field": "direction", "values": ["debit", "credit"]},
    leaf("amount", "gt", 0),
    leaf("amount", "gte", 50000),
    leaf("amount", "lt", 10**13),
    leaf("amount", "lte", 100),
    leaf("amount", "equals", 12345),
    {"op": "in", "field": "amount", "values": [100, 200]},
    {"op": "between", "field": "amount", "low": 100, "high": 100},
    leaf("account", "equals", 3),
    {"op": "in", "field": "account", "values": [1, 2]},
    leaf("date", "gte", "2026-04-01"),
    leaf("date", "equals", "2026-02-28"),
    {"op": "between", "field": "date", "low": "2026-04-01", "high": "2027-03-31"},
]


@pytest.mark.parametrize("raw", VALID, ids=[f"{r['field']}-{r['op']}" for r in VALID])
def test_valid_leaf(raw: dict[str, Any]) -> None:
    assert parse_condition(raw).op == raw["op"]


INVALID: list[tuple[Any, str]] = [
    (leaf("amount", "contains_word", "x"), "amount"),  # text operator on a number
    (leaf("subject", "gt", 1), "subject"),
    (leaf("direction", "between", 1), "between"),
    (leaf("channel", "starts_with", "UP"), "channel"),
    (leaf("account", "contains_phrase", "a b"), "account"),
    (leaf("date", "contains_word", "x"), "date"),
    (leaf("amount", "gt", 1.5), "value"),  # paise are whole numbers
    (leaf("amount", "gt", True), "value"),
    (leaf("amount", "gt", "100"), "amount"),
    (leaf("amount", "gt", -1), "amount"),
    (leaf("amount", "lte", 10**13 + 1), "amount"),
    (leaf("account", "equals", 0), "account"),
    (leaf("subject", "equals", 5), "subject"),
    (leaf("subject", "equals", ""), "text"),
    (leaf("subject", "equals", "  -- "), "text"),  # nothing left once punctuation is gone
    (leaf("subject", "contains_word", "pizza hut"), "one word"),
    (leaf("channel", "equals", "upi"), "channel"),
    (leaf("channel", "equals", "CHEQUE"), "channel"),
    (leaf("direction", "equals", "sideways"), "direction"),
    (leaf("date", "equals", "2026-13-01"), "date"),
    (leaf("date", "equals", "20260101"), "date"),
    (leaf("date", "equals", "2026-1-1"), "date"),
    (leaf("date", "equals", "2026-02-30"), "date"),
    (leaf("nothing", "equals", "x"), "field"),
    (leaf("subject", "matches", "x"), "op"),
    ({"op": "between", "field": "amount", "low": 200, "high": 100}, "low"),
    ({"op": "between", "field": "date", "low": "2026-05-01", "high": "2026-04-01"}, "low"),
    ({"op": "in", "field": "payee", "values": []}, "values"),
    ({"op": "in", "field": "amount", "values": [1.5]}, "values"),
    ({"op": "in", "field": "payee", "values": ["x"] * (MAX_ITEMS + 1)}, "values"),
    ({**leaf("subject", "equals", "x"), "extra": 1}, "extra"),
    ({"op": "all", "items": []}, "items"),
    ({"op": "any", "items": []}, "items"),
    ({"op": "not"}, "item"),
    ({"op": "not", "item": {}}, "op"),
    ("subject contains swiggy", "condition"),
    (None, "condition"),
    ([], "condition"),
]


@pytest.mark.parametrize("raw,mentions", INVALID, ids=[f"{i}" for i in range(len(INVALID))])
def test_invalid_leaf_is_refused(raw: Any, mentions: str) -> None:
    with pytest.raises(ValidationError) as e:
        parse_condition(raw)
    assert mentions in str(e.value)


def test_text_values_are_stored_in_the_form_they_are_compared_in() -> None:
    c = parse_condition(leaf("subject", "contains_phrase", "  Pizza-HUT! "))
    assert isinstance(c, Compare) and c.value == "pizza hut"
    c = parse_condition({"op": "in", "field": "payee", "values": ["ACME  Corp", "acme corp", "Globex"]})
    assert isinstance(c, OneOf) and c.values == ("acme corp", "globex")  # a repeat is dropped, the order kept


def test_a_bool_is_not_a_number() -> None:
    with pytest.raises(ValidationError):
        parse_condition({"op": "in", "field": "account", "values": [True]})


def nest(depth: int) -> dict[str, Any]:
    node: dict[str, Any] = leaf("direction", "equals", "debit")
    for _ in range(depth - 1):
        node = {"op": "not", "item": node}
    return node


def test_depth_is_capped() -> None:
    parse_condition(nest(MAX_DEPTH))
    with pytest.raises(ValidationError, match="deep"):
        parse_condition(nest(MAX_DEPTH + 1))


def test_a_hostile_depth_is_refused_not_recursed_into() -> None:
    with pytest.raises(ValidationError, match="deep"):
        parse_condition(nest(50_000))


def test_size_is_capped() -> None:
    wide = {"op": "any", "items": [leaf("direction", "equals", "debit")] * MAX_ITEMS}
    parse_condition(wide)
    with pytest.raises(ValidationError):
        parse_condition({"op": "any", "items": [leaf("direction", "equals", "debit")] * (MAX_ITEMS + 1)})
    # each branch is small, together they are not
    branches = [{"op": "all", "items": [leaf("direction", "equals", "debit")] * (MAX_ITEMS // 2)}] * (MAX_NODES // 50 + 2)
    with pytest.raises(ValidationError, match="large"):
        parse_condition({"op": "any", "items": branches})


def test_built_models_are_held_to_the_same_caps() -> None:
    node: Any = parse_condition(leaf("direction", "equals", "debit"))
    with pytest.raises(ValidationError, match="deep"):
        for _ in range(MAX_DEPTH + 1):
            node = NotOf(item=node)


def test_a_model_is_accepted_as_it_is() -> None:
    a = parse_condition(leaf("amount", "gt", 5))
    assert parse_condition(a) == a
    assert isinstance(parse_condition({"op": "all", "items": [a]}), AllOf)
    assert isinstance(parse_condition({"op": "between", "field": "amount", "low": 1, "high": 2}), Between)


# the directions a condition can be true for
def test_directions() -> None:
    debit, credit = (parse_condition(leaf("direction", "equals", d)) for d in ("debit", "credit"))
    other = parse_condition(leaf("subject", "contains_word", "x"))
    both = frozenset({"debit", "credit"})
    assert directions(debit) == {"debit"}
    assert directions(other) == both
    assert directions(AllOf(items=(debit, other))) == {"debit"}
    assert directions(AllOf(items=(debit, credit))) == frozenset()
    assert directions(parse_condition({"op": "any", "items": [leaf("direction", "equals", "debit"),
                                                              leaf("direction", "equals", "credit")]})) == both
    assert directions(NotOf(item=debit)) == {"credit"}
    assert directions(NotOf(item=AllOf(items=(debit, other)))) == both  # not worked out, so not narrowed


# the ruleset


def cat(key: str, kind: str = "expense", **kw: Any) -> dict[str, Any]:
    return {"key": key, "label": key.title(), "kind": kind, **kw}


def rule(ref: str, priority: int, category: str, when: dict[str, Any] | None = None, **kw: Any) -> dict[str, Any]:
    return {"ref": ref, "priority": priority, "category": category,
            "when": when or leaf("subject", "contains_word", "x"), **kw}


def ruleset(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"categories": [cat("food"), cat("salary", "income"), cat("refund", "income")],
                            "rules": [rule("food", 10, "food")], "refund_category": "refund"}
    return {**base, **kw}


def test_a_ruleset_round_trips_through_json() -> None:
    rs = RuleSet.model_validate(ruleset(rules=[rule("food", 10, "food", refund_eligible=True),
                                               rule("pay", 20, "salary", {"op": "not", "item": leaf("amount", "lt", 5)})]))
    assert RuleSet.model_validate_json(rs.model_dump_json()) == rs
    assert isinstance(rs.rules[0], Rule) and isinstance(rs.categories[0], RuleCategory)


RULESET_BAD: list[tuple[dict[str, Any], str]] = [
    (ruleset(categories=[]), "categor"),
    (ruleset(categories=[cat("food"), cat("food")]), "duplicate category"),
    (ruleset(categories=[cat("Food")]), "key"),
    (ruleset(categories=[cat("food", "weird")]), "kind"),
    (ruleset(categories=[{**cat("food"), "label": "  "}]), "label"),
    (ruleset(rules=[rule("a", 10, "food"), rule("a", 20, "food")]), "duplicate rule"),
    (ruleset(rules=[rule("a", 10, "food"), rule("b", 10, "food")]), "priority 10"),
    (ruleset(rules=[rule("a", 0, "food")]), "priority"),
    (ruleset(rules=[rule("A b", 10, "food")]), "ref"),
    (ruleset(rules=[rule("a", 10, "missing")]), "unknown category 'missing'"),
    (ruleset(refund_category="missing"), "refund_category"),
    (ruleset(refund_category="food"), "income"),
    (ruleset(rules=[rule("a", 10, "salary", refund_eligible=True)]), "expense"),
    (ruleset(rules=[rule("a", 10, "food", leaf("direction", "equals", "credit"), refund_eligible=True)]), "debit"),
    (ruleset(rules=[{**rule("a", 10, "food"), "extra": 1}]), "extra"),
    (ruleset(rules=[{**rule("a", 10, "food"), "when": nest(MAX_DEPTH + 1)}]), "deep"),
]


@pytest.mark.parametrize("raw,mentions", RULESET_BAD, ids=[f"{i}" for i in range(len(RULESET_BAD))])
def test_bad_ruleset_is_refused(raw: dict[str, Any], mentions: str) -> None:
    with pytest.raises(ValidationError) as e:
        RuleSet.model_validate(raw)
    assert mentions in str(e.value)


def test_a_ruleset_without_rules_or_refund_category_is_valid() -> None:
    RuleSet.model_validate(ruleset(rules=[], refund_category=None))



def test_the_checksum_follows_the_content_not_the_order_rules_are_listed_in() -> None:
    a = RuleSet.model_validate(ruleset(rules=[rule("a", 10, "food"), rule("b", 20, "salary")]))
    b = RuleSet.model_validate(ruleset(rules=[rule("b", 20, "salary"), rule("a", 10, "food")]))
    assert a.checksum() == b.checksum() and len(a.checksum()) == 64
    assert a.checksum() == RuleSet.model_validate_json(a.model_dump_json()).checksum()
    assert a.checksum() != RuleSet.model_validate(ruleset(rules=[rule("a", 10, "food"), rule("b", 21, "salary")])).checksum()
    assert a.checksum() != RuleSet.model_validate(ruleset(refund_category=None, rules=a.model_dump()["rules"])).checksum()
    # the categories are shown in the order given, so that order is content
    flipped = ruleset(categories=[cat("salary", "income"), cat("food"), cat("refund", "income")],
                      rules=[rule("a", 10, "food"), rule("b", 20, "salary")])
    assert a.checksum() != RuleSet.model_validate(flipped).checksum()
