"""Running a ruleset: compile its conditions once, then decide a row from its facts.

First match by priority wins. Three behaviours are the engine's own and no rule can say them: a manual category is
never proposed a change; a credit that no rule took is a refund when an eligible expense rule matches it as a debit;
and a leg of a confirmed transfer that the rules left uncategorised, or called a plain fund transfer, is Self transfer.
"""

import operator
from collections.abc import Callable
from dataclasses import dataclass, replace

from app.rules.dsl import AllOf, AnyOf, Between, Compare, Node, NotOf, OneOf
from app.rules.facts import Facts
from app.rules.ruleset import RuleSet

SELF_TRANSFER = "self_transfer"
# What the rules say about a bank transfer before the owner confirms it as their own: nothing, or "money sent to
# another person". Any other category is more specific than a transfer, and is kept.
UNCONFIRMED_TRANSFER = (None, "fund_transfers")
SOURCES = ("none", "rule", "manual")

Predicate = Callable[[Facts], bool]


def _leaf(c: Compare | OneOf | Between) -> Predicate:
    get = operator.attrgetter(c.field)
    if isinstance(c, OneOf):
        allowed = frozenset(c.values)
        return lambda f: get(f) in allowed
    if isinstance(c, Between):
        lo, hi = c.low, c.high
        return lambda f: lo <= get(f) <= hi
    v, op = c.value, c.op
    if op == "equals":
        return lambda f: get(f) == v
    if op == "gt":
        return lambda f: get(f) > v
    if op == "gte":
        return lambda f: get(f) >= v
    if op == "lt":
        return lambda f: get(f) < v
    if op == "lte":
        return lambda f: get(f) <= v
    if op == "starts_with":
        return lambda f: (s := get(f)) is not None and s.startswith(v)
    if op == "contains_substr":
        return lambda f: (s := get(f)) is not None and v in s
    needle = f" {v} "  # a word or a phrase: whole words of the single-spaced text
    return lambda f: (s := get(f)) is not None and needle in f" {s} "


def _text_group(field: str, leaves: list[Compare]) -> Predicate:
    """Read the text once and split or pad it only when a whole-word or phrase test needs it."""
    get = operator.attrgetter(field)
    singles = frozenset(c.value for c in leaves if c.op == "contains_word")
    needles = tuple(f" {c.value} " for c in leaves if c.op == "contains_phrase")
    substrings = frozenset(str(c.value) for c in leaves if c.op == "contains_substr")

    def run(f: Facts) -> bool:
        s = get(f)
        if s is None:
            return False
        if singles and not singles.isdisjoint(s.split()):
            return True
        if needles:
            padded = f" {s} "
            for n in needles:
                if n in padded:
                    return True
        for substring in substrings:
            if substring in s:
                return True
        return False

    return run


def _any_of(c: AnyOf) -> Predicate:
    grouped: dict[str, list[Compare]] = {}
    rest: list[Node] = []
    for i in c.items:
        if isinstance(i, Compare) and i.op in ("contains_word", "contains_phrase", "contains_substr"):
            grouped.setdefault(i.field, []).append(i)
        else:
            rest.append(i)
    parts = tuple([_text_group(field, leaves) for field, leaves in grouped.items()]
                  + [compile_condition(i) for i in rest])

    def run(f: Facts) -> bool:
        for p in parts:
            if p(f):
                return True
        return False

    return run


def _all_of(c: AllOf) -> Predicate:
    parts = tuple(compile_condition(i) for i in c.items)

    def run(f: Facts) -> bool:
        for p in parts:
            if not p(f):
                return False
        return True

    return run


def compile_condition(c: Node) -> Predicate:
    """A function of the facts. A value a row does not have (no payee, no channel) satisfies no positive test."""
    if isinstance(c, AllOf):
        return _all_of(c)
    if isinstance(c, AnyOf):
        return _any_of(c)
    if isinstance(c, NotOf):
        inner = compile_condition(c.item)
        return lambda f: not inner(f)
    return _leaf(c)


def evaluate(c: Node, facts: Facts) -> bool:
    return compile_condition(c)(facts)


@dataclass(frozen=True, slots=True)
class Decision:
    key: str | None
    source: str  # rule | none
    rule: str | None  # the rule that decided it; None when nothing did or the transfer built-in did
    via: str  # rule | refund | confirmed_transfer | none


_NONE = Decision(None, "none", None, "none")


class Engine:
    def __init__(self, ruleset: RuleSet) -> None:
        ordered = sorted(ruleset.rules, key=lambda r: r.priority)
        compiled = [(r, compile_condition(r.when)) for r in ordered]
        self._rules = tuple((r.ref, r.category, test) for r, test in compiled)
        self._eligible = tuple((r.ref, test) for r, test in compiled if r.refund_eligible)
        self._refund = ruleset.refund_category
        self._has_self_transfer = any(c.key == SELF_TRANSFER for c in ruleset.categories)

    def classify(self, facts: Facts) -> Decision:
        """What the rules say about a row, as a row with no category and no transfer would get it."""
        for ref, key, test in self._rules:
            if test(facts):
                return Decision(key, "rule", ref, "rule")
        if facts.direction == "credit" and self._refund is not None and self._eligible:
            as_debit = replace(facts, direction="debit")
            for ref, test in self._eligible:
                if test(as_debit):
                    return Decision(self._refund, "rule", ref, "refund")
        return _NONE

    def confirmed_transfer_category(self, key: str | None) -> str | None:
        return SELF_TRANSFER if key in UNCONFIRMED_TRANSFER and self._has_self_transfer else key

    def propose(self, facts: Facts, current_key: str | None, current_source: str, *,
                confirmed_transfer: bool = False) -> Decision | None:
        """The change a rules run would make to a row holding (`current_key`, `current_source`), or None when it
        would leave it alone. A manual row is always left alone."""
        if current_source not in SOURCES:
            raise ValueError(f"unknown category source '{current_source}'")
        if current_source == "manual":
            return None
        d = self.classify(facts)
        if confirmed_transfer and (own := self.confirmed_transfer_category(d.key)) != d.key:
            d = Decision(own, "rule", None, "confirmed_transfer")
        return None if (d.key, d.source) == (current_key, current_source) else d


def compile_rules(ruleset: RuleSet) -> Engine:
    return Engine(ruleset)
