"""The condition language: a validated tree over a fixed list of fields and operators.

No regular expressions, expressions or SQL: a rule can say only what this module can parse, so a rule from any
source (a person, an import, a model) is checked the same way before it is stored or run. Text is compared in the
form `categorize.words` gives, so a value is stored in that form.
"""

import re
from datetime import date as _date
from typing import Annotated, Literal, Union

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StrictInt, StrictStr, TypeAdapter, ValidationInfo
from pydantic import field_validator, model_validator

from app.categorize import words
from app.money import MAX_PAISE
from app.narration import CHANNELS

MAX_DEPTH = 8  # levels of all, any and not, the test at the bottom included
MAX_NODES = 1000
MAX_ITEMS = 200  # branches of one all or any, values of one in
MAX_TEXT = 200

DIRECTIONS = ("debit", "credit")
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

_TEXT_OPS = frozenset({"contains_word", "contains_phrase", "contains_substr", "equals", "starts_with", "in"})
_NUMBER_OPS = frozenset({"equals", "in", "gt", "gte", "lt", "lte", "between"})
_ENUM_OPS = frozenset({"equals", "in"})
# field -> (kind of value, operators it takes)
FIELDS: dict[str, tuple[str, frozenset[str]]] = {
    "subject": ("text", _TEXT_OPS),
    "narration": ("text", _TEXT_OPS),
    "payee": ("text", _TEXT_OPS),
    "amount": ("paise", _NUMBER_OPS),
    "direction": ("direction", _ENUM_OPS),
    "account": ("id", _ENUM_OPS),
    "channel": ("channel", _ENUM_OPS),
    "date": ("date", _NUMBER_OPS),
}
FieldName = Literal["subject", "narration", "payee", "amount", "direction", "account", "channel", "date"]


def _value(field: str, op: str, v: object) -> str | int:
    """One value of a test, checked for the field and brought to the form it is compared in."""
    kind = FIELDS[field][0]
    if kind == "text":
        if not isinstance(v, str):
            raise ValueError(f"{field} takes text")
        if len(v) > MAX_TEXT:
            raise ValueError(f"text is longer than {MAX_TEXT} characters")
        out = words(v)
        if not out:
            raise ValueError("text has no letters or digits")
        if op == "contains_word" and " " in out:
            raise ValueError("contains_word takes one word; use contains_phrase for more")
        return out
    if kind in ("paise", "id"):
        if not isinstance(v, int) or isinstance(v, bool):
            raise ValueError(f"{field} takes a whole number" + (" of paise" if kind == "paise" else ""))
        if kind == "paise" and not 0 <= v <= MAX_PAISE:
            raise ValueError(f"{field} must be between 0 and {MAX_PAISE} paise")
        if kind == "id" and v < 1:
            raise ValueError(f"{field} is an id of 1 or more")
        return v
    if not isinstance(v, str):
        raise ValueError(f"{field} takes text")
    if kind == "direction" and v not in DIRECTIONS:
        raise ValueError(f"direction must be one of {', '.join(DIRECTIONS)}")
    if kind == "channel" and v not in CHANNELS:
        raise ValueError(f"channel must be one of {', '.join(CHANNELS)}")
    if kind == "date":
        try:
            if not _ISO_DATE.fullmatch(v):
                raise ValueError
            _date.fromisoformat(v)
        except ValueError:
            raise ValueError("date must be a real day written YYYY-MM-DD") from None
    return v


class _Leaf(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    field: FieldName

    @model_validator(mode="after")
    def _op_fits_field(self) -> "_Leaf":
        op = getattr(self, "op")
        if op not in FIELDS[self.field][1]:
            raise ValueError(f"op '{op}' does not apply to field '{self.field}'")
        return self


class Compare(_Leaf):
    """One value against the field: a text match, equality, or a bound."""
    op: Literal["contains_word", "contains_phrase", "contains_substr", "equals", "starts_with", "gt", "gte", "lt", "lte"]
    value: StrictStr | StrictInt

    @field_validator("value")
    @classmethod
    def _checked(cls, v: str | int, info: ValidationInfo) -> str | int:
        return v if "field" not in info.data or "op" not in info.data else _value(info.data["field"], info.data["op"], v)


class OneOf(_Leaf):
    op: Literal["in"]
    values: Annotated[tuple[StrictStr | StrictInt, ...], Field(min_length=1, max_length=MAX_ITEMS)]

    @field_validator("values")
    @classmethod
    def _checked(cls, vs: tuple[str | int, ...], info: ValidationInfo) -> tuple[str | int, ...]:
        if "field" not in info.data:
            return vs
        return tuple(dict.fromkeys(_value(info.data["field"], "in", v) for v in vs))  # a repeat is dropped


class Between(_Leaf):
    """Both ends are included."""
    op: Literal["between"]
    low: StrictStr | StrictInt
    high: StrictStr | StrictInt

    @field_validator("low", "high")
    @classmethod
    def _checked(cls, v: str | int, info: ValidationInfo) -> str | int:
        return v if "field" not in info.data else _value(info.data["field"], "between", v)

    @model_validator(mode="after")
    def _ordered(self) -> "Between":
        if self.low > self.high:  # type: ignore[operator]  # both ends are one kind: the field fixes it
            raise ValueError("low must not be above high")
        return self


class AllOf(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    op: Literal["all"] = "all"
    items: Annotated[tuple["Condition", ...], Field(min_length=1, max_length=MAX_ITEMS)]

    @model_validator(mode="after")
    def _within_caps(self) -> "AllOf":
        _measure(self)
        return self


class AnyOf(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    op: Literal["any"] = "any"
    items: Annotated[tuple["Condition", ...], Field(min_length=1, max_length=MAX_ITEMS)]

    @model_validator(mode="after")
    def _within_caps(self) -> "AnyOf":
        _measure(self)
        return self


class NotOf(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    op: Literal["not"] = "not"
    item: "Condition"

    @model_validator(mode="after")
    def _within_caps(self) -> "NotOf":
        _measure(self)
        return self


Condition = Annotated[Union[AllOf, AnyOf, NotOf, Compare, OneOf, Between], Field(discriminator="op")]
Node = AllOf | AnyOf | NotOf | Compare | OneOf | Between
for _m in (AllOf, AnyOf, NotOf):
    _m.model_rebuild()


def _children(node: object) -> list[object]:
    if isinstance(node, (AllOf, AnyOf)):
        return list(node.items)
    if isinstance(node, NotOf):
        return [node.item]
    if isinstance(node, dict):
        items, item = node.get("items"), node.get("item")
        if isinstance(items, (list, tuple)):
            return list(items)
        if item is not None:
            return [item]
    return []


def _measure(root: object) -> None:
    """Refuse a tree that is too deep or too large, walking it without recursion so a hostile one cannot
    exhaust the stack."""
    stack: list[tuple[object, int]] = [(root, 1)]
    nodes = 0
    while stack:
        node, depth = stack.pop()
        if depth > MAX_DEPTH:
            raise ValueError(f"condition is nested too deep (more than {MAX_DEPTH} levels)")
        nodes += 1
        if nodes > MAX_NODES:
            raise ValueError(f"condition is too large (more than {MAX_NODES} parts)")
        stack.extend((c, depth + 1) for c in _children(node))


def _guard(raw: object) -> object:
    if not isinstance(raw, (dict, BaseModel)):
        raise ValueError("a condition must be an object")
    _measure(raw)
    return raw


GuardedCondition = Annotated[Condition, BeforeValidator(_guard)]
_ADAPTER: TypeAdapter[Node] = TypeAdapter(GuardedCondition)


def parse_condition(raw: object) -> Node:
    """The condition `raw` (a dict, as stored, or a built model), or a ValidationError saying what is wrong."""
    return _ADAPTER.validate_python(raw)


_BOTH = frozenset(DIRECTIONS)


def _leaf_directions(c: Compare | OneOf | Between) -> frozenset[str]:
    if c.field != "direction":
        return _BOTH
    return frozenset(map(str, c.values)) if isinstance(c, OneOf) else frozenset({str(c.value)}) if isinstance(c, Compare) else _BOTH


def directions(c: Node) -> frozenset[str]:
    """The directions a row can have and still satisfy `c`: an over-estimate, never an under-estimate, so a
    condition that cannot be true for a debit is known to be one."""
    if isinstance(c, AllOf):
        return frozenset.intersection(*(directions(i) for i in c.items))
    if isinstance(c, AnyOf):
        return frozenset.union(*(directions(i) for i in c.items))
    if isinstance(c, NotOf):
        inner = c.item
        if isinstance(inner, NotOf):
            return directions(inner.item)
        if isinstance(inner, (Compare, OneOf)) and inner.field == "direction":
            return _BOTH - _leaf_directions(inner)
        return _BOTH
    return _leaf_directions(c)
