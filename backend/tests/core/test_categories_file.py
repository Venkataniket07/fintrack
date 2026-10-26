"""categories.yaml and its loader (task 2.1). The error cases use invented category files."""

import re
from pathlib import Path

import pytest

from app.categorize import KINDS, CategoryFileError, load_categories, parse_categories
from app.narration import CHANNELS

ONE = """
categories:
  - key: food
    label: Food
    kind: expense
    keywords: [Swiggy,  "INT.PD", zomato]
"""


def test_shipped_file_loads() -> None:
    cats = load_categories()
    assert cats.items
    assert {c.kind for c in cats.items} <= set(KINDS)
    assert {ch for c in cats.items for ch in c.channels} <= set(CHANNELS)
    assert cats.refund_key is not None
    refund = cats.get(cats.refund_key)
    assert refund is not None and refund.kind == "income"


def test_shipped_spend_exclusions() -> None:
    """User decisions (2026-10-22): own money moving is never spend."""
    cats = load_categories()
    excluded = {c.key for c in cats.items if c.exclude_from_spend}
    assert excluded == {"cash_withdrawal", "cash_deposit", "auto_sweep", "credit_card_payment", "self_transfer",
                        "tax_tds"}


def test_self_transfer_is_a_hand_chosen_transfer_category() -> None:
    """User (2026-10-26): a category for rows that move own money between own accounts. No rule sets it."""
    cats = {c.key: c for c in load_categories().items}
    c = cats["self_transfer"]
    assert (c.label, c.kind, c.keywords, c.channels) == ("Self transfer", "transfer", (), ())
    assert c.exclude_from_spend


def test_keywords_are_normalised_and_defaults_apply() -> None:
    (food,) = parse_categories(ONE).items
    assert food.keywords == ("swiggy", "int pd", "zomato")
    assert (food.channels, food.exclude_from_spend) == ((), False)


def test_channels_and_exclude_from_spend() -> None:
    cats = parse_categories("""
categories:
  - {key: cash_withdrawal, label: Cash withdrawal, kind: transfer, channels: [ATM]}
  - {key: sweep, label: Sweep, kind: transfer, keywords: [sweep tfr], exclude_from_spend: true}
""")
    assert cats.items[0].channels == ("ATM",)
    assert cats.items[1].exclude_from_spend is True


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(CategoryFileError, match="not found"):
        load_categories(tmp_path / "categories.yaml")


def entry(**fields: str) -> str:
    base = {"key": "food", "label": "Food", "kind": "expense", "keywords": "[swiggy]"} | fields
    return "categories:\n  - " + "\n    ".join(f"{k}: {v}" for k, v in base.items() if v != "-") + "\n"


@pytest.mark.parametrize("text, message", [
    (ONE + "  - {key: food, label: Food again, kind: expense, keywords: [dominos]}\n", "category 2 'food': duplicate key"),
    (entry(kind="spend"), "unknown kind 'spend'"),
    (entry(keywords="[]"), "keywords must not be empty"),
    (entry(keywords="[swiggy, '  ']"), "keyword 2 has no letters or digits"),
    (entry(channels="[TELEGRAPH]"), "unknown channel 'TELEGRAPH'"),
    (ONE + "  - {key: dining, label: Dining, kind: expense, keywords: [SWIGGY]}\n",
     "category 2 'dining': keyword 'swiggy' is already in 'food'"),
    (entry(keyword="[swiggy]"), "unknown field 'keyword'"),
    (entry(key="'Food Dining'"), "key must be lower-case letters, digits and _"),
    (entry(label="''"), "label must not be blank"),
    (entry(exclude_from_spend="'no'"), "exclude_from_spend must be true or false"),
    (entry(keywords="swiggy"), "keywords must be a list"),
    ("categories: {food: 1}\n", "categories must be a list"),
    ("categories: []\n", "no categories"),
    ("food: [swiggy]\n", "unknown top-level field 'food'"),
    ("categories: [\n", "not valid YAML"),
    ("refund_category: refund\n" + ONE, "refund_category 'refund' is not a category"),
    ("refund_category: food\n" + ONE, "refund_category 'food' must be an income category"),
])
def test_clear_errors(text: str, message: str) -> None:
    with pytest.raises(CategoryFileError, match=re.escape(message)) as e:
        parse_categories(text, "test.yaml")
    assert str(e.value).startswith("test.yaml: ")


def test_a_category_without_keywords_or_channels_is_chosen_by_hand_only() -> None:
    (food,) = parse_categories(entry(keywords="-")).items
    assert (food.keywords, food.channels) == ((), ())


def test_shipped_everyday_categories_for_payments_to_people() -> None:
    """User (2026-10-26, phase 9R): a payment to a person is categorised by what it was for."""
    cats = {c.key: c for c in load_categories().items}
    for key in ("personal_care", "professional_services", "home_services", "gifts_donations"):
        assert cats[key].kind == "expense", key
        assert not cats[key].exclude_from_spend, key
    assert (cats["professional_services"].keywords, cats["professional_services"].channels) == ((), ())
