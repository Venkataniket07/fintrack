"""The facts a rule can see about a row: the same text the legacy engine matches on, plus the row's own fields."""

from dataclasses import dataclass

from app.categorize import _subject, words
from app.narration import Narration
from app.rules.dsl import DIRECTIONS


@dataclass(frozen=True, slots=True)
class Facts:
    subject: str  # what a keyword may match: the counterparty on a rail (UPI, IMPS, NEFT, RTGS), else the whole narration
    narration: str  # the whole cleaned narration, in the same form
    payee: str | None
    amount: int  # paise, never negative; the side is `direction`
    direction: str  # debit | credit
    account: int
    channel: str | None
    date: str  # ISO, as stored


def build_facts(n: Narration, direction: str, amount_paise: int, account_id: int, txn_date: str, *,
                payee: str | None = None) -> Facts:
    """`payee` is the resolved counterparty when the caller has one; without it, the name the narration gives."""
    if direction not in DIRECTIONS:
        raise ValueError(f"direction must be one of {', '.join(DIRECTIONS)}, not '{direction}'")
    name = n.name if payee is None else payee
    return Facts(_subject(n).strip(), words(n.text), (words(name) or None) if name else None, amount_paise, direction,
                 account_id, n.channel, txn_date)
