"""A ruleset: the categories and the rules that choose among them, checked as a whole.

A ruleset is a value. It is read from the database or built from the legacy file, validated once, and then only
compiled and run (`engine`); nothing here touches storage.
"""

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.rules.dsl import GuardedCondition, directions

KEY = r"^[a-z][a-z0-9_]*$"  # pydantic searches, so the pattern holds its own anchors
REF = r"^[a-z0-9][a-z0-9_.-]{0,63}$"
MAX_CATEGORIES = 500
MAX_RULES = 5000
MAX_PRIORITY = 1_000_000


class RuleCategory(BaseModel):
    """What reports read: the kind decides the side a row is on, `exclude_from_spend` keeps it out of spending."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: Annotated[str, Field(pattern=KEY)]
    label: Annotated[str, Field(max_length=200)]
    kind: Literal["income", "expense", "transfer", "investment"]
    exclude_from_spend: bool = False

    @field_validator("label")
    @classmethod
    def _label(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("label must not be blank")
        return v.strip()


class Rule(BaseModel):
    """When `when` is true of a row, the row gets `category`. Lower `priority` is tried first."""
    model_config = ConfigDict(frozen=True, extra="forbid")

    ref: Annotated[str, Field(pattern=REF)]  # names the rule in a run's log; unique in the ruleset
    priority: Annotated[int, Field(strict=True, ge=1, le=MAX_PRIORITY)]
    when: GuardedCondition
    category: Annotated[str, Field(pattern=KEY)]
    # A credit that no rule takes is a refund when this rule would have matched it as a debit: money back from a merchant.
    refund_eligible: bool = False


class RuleSet(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    categories: Annotated[tuple[RuleCategory, ...], Field(min_length=1, max_length=MAX_CATEGORIES)]
    rules: Annotated[tuple[Rule, ...], Field(max_length=MAX_RULES)] = ()
    refund_category: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "RuleSet":
        kinds: dict[str, str] = {}
        for c in self.categories:
            if c.key in kinds:
                raise ValueError(f"duplicate category '{c.key}'")
            kinds[c.key] = c.kind
        refs: set[str] = set()
        priorities: dict[int, str] = {}
        for r in self.rules:
            if r.ref in refs:
                raise ValueError(f"duplicate rule '{r.ref}'")
            refs.add(r.ref)
            if r.priority in priorities:
                raise ValueError(f"priority {r.priority} is used by '{priorities[r.priority]}' and '{r.ref}'")
            priorities[r.priority] = r.ref
            if r.category not in kinds:
                raise ValueError(f"rule '{r.ref}': unknown category '{r.category}'")
            if r.refund_eligible:
                if kinds[r.category] != "expense":
                    raise ValueError(f"rule '{r.ref}': a refund_eligible rule must be for an expense category")
                if "debit" not in directions(r.when):
                    raise ValueError(f"rule '{r.ref}': a refund_eligible rule must be able to match a debit")
        if self.refund_category is not None:
            if self.refund_category not in kinds:
                raise ValueError(f"refund_category '{self.refund_category}' is not a category")
            if kinds[self.refund_category] != "income":
                raise ValueError(f"refund_category '{self.refund_category}' must be an income category")
        return self

    def checksum(self) -> str:
        """sha256 of the content. Rules are taken in priority order, so the order they were listed in does not matter;
        categories keep their order, as that is the order they are shown in."""
        body = self.model_dump(mode="json")
        body["rules"] = sorted(body["rules"], key=lambda r: r["priority"])
        return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
