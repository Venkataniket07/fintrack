"""The Rules page keeps its own copy of the condition language's fields and operators, so the form offers only what the
backend accepts. This holds the copy to `app.rules.dsl`."""

import json
from pathlib import Path

from app.narration import CHANNELS
from app.rules import dsl

COPY = Path(__file__).resolve().parents[3] / "frontend" / "src" / "app" / "pages" / "rules" / "dsl-fields.json"


def test_the_frontends_fields_and_operators_are_the_backends() -> None:
    copy = json.loads(COPY.read_text(encoding="utf-8"))
    assert {name: (f["kind"], frozenset(f["ops"])) for name, f in copy["fields"].items()} == dsl.FIELDS
    assert all(len(f["ops"]) == len(set(f["ops"])) for f in copy["fields"].values())


def test_the_frontends_choices_and_limits_are_the_backends() -> None:
    copy = json.loads(COPY.read_text(encoding="utf-8"))
    assert tuple(copy["directions"]) == dsl.DIRECTIONS
    assert tuple(copy["channels"]) == CHANNELS
    assert copy["limits"] == {"maxDepth": dsl.MAX_DEPTH, "maxItems": dsl.MAX_ITEMS, "maxText": dsl.MAX_TEXT}
