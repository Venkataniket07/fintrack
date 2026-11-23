"""The legacy rule engine against a recorded corpus. A replacement engine must reproduce every row of it
(tests/fixtures/rules_parity). The rules are a frozen copy, so editing categories.yaml never moves this test."""

import json
from pathlib import Path

import pytest

from app.categorize import Categories, categorize, parse_categories
from app.narration import parse

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "rules_parity"
CASES = json.loads((FIXTURES / "corpus.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def cats() -> Categories:
    return parse_categories((FIXTURES / "categories.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[f"{i}-{c['direction']}" for i, c in enumerate(CASES)])
def test_corpus_row(cats: Categories, case: dict[str, str | None]) -> None:
    assert categorize(parse(str(case["text"])), str(case["direction"]), cats) == (case["key"], case["source"])


def test_corpus_exercises_every_rule(cats: Categories) -> None:
    got = {c["key"] for c in CASES}
    # self_transfer and the empty-rule categories are never set by a rule
    assert {c.key for c in cats.items if c.keywords or c.channels} | {"refund", None} <= got


def test_corpus_has_both_sides_of_each_text() -> None:
    texts = {c["text"] for c in CASES}
    assert all({"debit", "credit"} <= {c["direction"] for c in CASES if c["text"] == t} for t in texts)
