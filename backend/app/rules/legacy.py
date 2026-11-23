"""The shipped categories file as a ruleset, so the new engine can be held to what the old one does."""

from typing import Any

from app.categorize import Categories, Category
from app.rules.ruleset import RuleSet

_SIDE = {"income": "credit", "expense": "debit"}  # a transfer or an investment can be on either side
PRIORITY_STEP = 10  # room between categories, and one slot after a category's keyword rule for its channel rule


def _leaf(field: str, op: str, value: str) -> dict[str, Any]:
    return {"op": op, "field": field, "value": value}


def _with_side(c: Category, test: dict[str, Any]) -> dict[str, Any]:
    side = _SIDE.get(c.kind)
    return test if side is None else {"op": "all", "items": [_leaf("direction", "equals", side), test]}


def _keywords(c: Category) -> dict[str, Any]:
    leaves = [_leaf("subject", "contains_phrase" if " " in k else "contains_word", k) for k in c.keywords]
    return _with_side(c, leaves[0] if len(leaves) == 1 else {"op": "any", "items": leaves})


def _channels(c: Category) -> dict[str, Any]:
    test = (_leaf("channel", "equals", c.channels[0]) if len(c.channels) == 1
            else {"op": "in", "field": "channel", "values": list(c.channels)})
    return _with_side(c, test)


def ruleset_from_categories(cats: Categories) -> RuleSet:
    """Each category becomes a rule for its keywords and, if it takes whole channels, a second rule just after it:
    the keyword rule alone can mark a credit as a refund, as the legacy fallback ignores channels. Priority is the
    file's order, so first match wins as it did. A category with neither (Self transfer, Refund) gets no rule."""
    rules: list[dict[str, Any]] = []
    for i, c in enumerate(cats.items, 1):
        base = i * PRIORITY_STEP
        if c.keywords:
            rules.append({"ref": c.key, "priority": base, "category": c.key, "when": _keywords(c),
                          "refund_eligible": c.kind == "expense"})
        if c.channels:
            ref, priority = (f"{c.key}.channel", base + 1) if c.keywords else (c.key, base)
            rules.append({"ref": ref, "priority": priority, "category": c.key, "when": _channels(c)})
    return RuleSet.model_validate({
        "categories": [{"key": c.key, "label": c.label, "kind": c.kind, "exclude_from_spend": c.exclude_from_spend}
                       for c in cats.items],
        "rules": rules, "refund_category": cats.refund_key})
