"""The database-shaped engine against the legacy one: the recorded corpus, and generated narrations for both the frozen
rules and the shipped categories.yaml. The two must give the same (key, source) for every row."""

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.categorize import Categories, categorize, load_categories, parse_categories
from app.narration import CHANNELS, parse
from app.rules.engine import Engine, compile_rules
from app.rules.facts import build_facts
from app.rules.legacy import ruleset_from_categories

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "rules_parity"
CASES = json.loads((FIXTURES / "corpus.json").read_text(encoding="utf-8"))
SHIPPED = load_categories()
SHIPPED_ENGINE = compile_rules(ruleset_from_categories(SHIPPED))
FROZEN = parse_categories((FIXTURES / "categories.yaml").read_text(encoding="utf-8"))
FROZEN_ENGINE = compile_rules(ruleset_from_categories(FROZEN))


def new(text: str, direction: str, engine: Engine) -> tuple[str | None, str]:
    d = engine.classify(build_facts(parse(text), direction, 12345, 1, "2026-04-05"))
    return d.key, d.source


@pytest.mark.parametrize("case", CASES, ids=[f"{i}-{c['direction']}" for i, c in enumerate(CASES)])
def test_corpus_row(case: dict[str, str | None]) -> None:
    assert new(str(case["text"]), str(case["direction"]), FROZEN_ENGINE) == (case["key"], case["source"])


def test_the_translation_keeps_the_order_and_the_sides() -> None:
    rs = ruleset_from_categories(FROZEN)
    assert [c.key for c in rs.categories] == [c.key for c in FROZEN.items]
    assert rs.refund_category == "refund"
    by_ref = {r.ref: r for r in rs.rules}
    assert [r.priority for r in rs.rules] == sorted(r.priority for r in rs.rules)
    # a category with nothing to match gives no rule; the others one for words and one for channels
    assert "self_transfer" not in by_ref and "refund" not in by_ref
    assert {"food", "loan_emi", "loan_emi.channel", "fund_transfers", "cash_withdrawal"} <= set(by_ref)
    assert by_ref["food"].priority < by_ref["salary"].priority
    assert by_ref["loan_emi"].priority + 1 == by_ref["loan_emi.channel"].priority
    # only a keyword rule of an expense category can mark a credit as a refund
    assert {r.ref for r in rs.rules if r.refund_eligible} == {"food", "groceries", "subscriptions", "loan_emi"}
    assert all(r.category == r.ref.split(".")[0] for r in rs.rules)


def test_the_shipped_categories_translate_to_a_valid_ruleset() -> None:
    cats = SHIPPED
    rs = ruleset_from_categories(cats)
    assert {r.category for r in rs.rules} == {c.key for c in cats.items if c.keywords or c.channels}
    assert len({r.priority for r in rs.rules}) == len(rs.rules)


# generated narrations

_NOISE = ("test person", "ref", "order", "000123", "payment", "to", "from", "ltd", "x", "a", "pay", "bank")
_SEPARATORS = ("-", " ", "/", "*", "@ybl", " - ")


def _narrations(keywords: list[str]) -> st.SearchStrategy[str]:
    piece = st.one_of(st.sampled_from(keywords), st.sampled_from(_NOISE), st.sampled_from(CHANNELS),
                      st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789 -@./", max_size=12))
    return st.lists(st.tuples(piece, st.sampled_from(_SEPARATORS)), min_size=0, max_size=7).map(
        lambda ps: "".join(p + s for p, s in ps)).map(lambda t: t.upper() if len(t) % 2 else t)


def _agree(cats: Categories, engine: Engine) -> None:
    keywords = [k for c in cats.items for k in c.keywords]

    @settings(max_examples=400, deadline=None)
    @given(_narrations(keywords), st.sampled_from(("debit", "credit")))
    def check(text: str, direction: str) -> None:
        assert new(text, direction, engine) == categorize(parse(text), direction, cats), (text, direction)

    check()


def test_generated_narrations_agree_on_the_frozen_rules() -> None:
    _agree(FROZEN, FROZEN_ENGINE)


def test_generated_narrations_agree_on_the_shipped_rules() -> None:
    _agree(SHIPPED, SHIPPED_ENGINE)


def test_every_shipped_keyword_agrees_as_a_word_a_phrase_and_a_part_of_a_word() -> None:
    cats, engine = SHIPPED, SHIPPED_ENGINE
    for c in cats.items:
        for k in c.keywords:
            for text in (f"UPI-{k}-{k.replace(' ', '')}@ybl-HDFC0000001-428157026989-ORDER", f"{k} 000123 REF",
                         f"UPI-{k}z-other@ybl-HDFC0000001-428157026989-ORDER", f"x{k} 000123"):
                for direction in ("debit", "credit"):
                    assert new(text, direction, engine) == categorize(parse(text), direction, cats), (text, direction)
