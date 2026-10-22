"""Transfer matching (task 8.1, F6): which pairs of rows may be one movement of the user's own money.

Pure functions, no database. A pair is a debit in one account and a credit of the same amount in another
within 3 days, and it is offered only with evidence that the money is the user's own: a confirmed own
name or VPA in a narration, or the other account's number. Amount and date alone are not enough, since
unrelated round-sum payments often line up. The matcher only suggests; the user confirms.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from app.narration import parse

MAX_DAYS = 3
NOT_ACCOUNT_TO_ACCOUNT = frozenset({"ATM", "CDM", "CASH", "POS"})  # cash and card rows never pair bank to bank
_DATE_POINTS = {0: 25, 1: 20, 2: 10, 3: 5}
_AMOUNT = 30
_EVIDENCE = 20  # per leg
_SAME_CHANNEL = 5
_RIVAL = -10  # per other row that fits equally, up to two
_SWEEP = re.compile(r"(?<![A-Z])SWEEP TFR DR(?![A-Z])")  # SBI auto sweep to the MOD deposit
_MIN_WORDS_IN_TEXT = 2  # a shorter alias must be the whole name field, not a run inside the text


@dataclass(frozen=True)
class Identity:
    """What the user has confirmed is theirs: normalised name aliases and VPAs of the self party."""
    names: frozenset[str]
    vpas: frozenset[str]


@dataclass(frozen=True)
class Leg:
    """One statement row, with what scoring reads."""
    id: int
    account_id: int
    direction: str  # debit | credit
    txn_date: str  # ISO
    amount_paise: int
    narration: str
    channel: str | None
    account_no: str | None  # the row's own account's masked number


@dataclass(frozen=True)
class Reason:
    code: str  # amount | date | own_name | own_vpa | own_account | channel | rivals | sweep | manual | one_sided
    text: str  # shown to the user; never holds a name, VPA, number or amount
    points: int = 0


@dataclass(frozen=True)
class Match:
    debit_id: int
    credit_id: int
    score: int  # 0..100
    days_apart: int
    reasons: tuple[Reason, ...]


def _last4(masked: str | None) -> str | None:
    digits = re.sub(r"\D", "", masked or "")
    return digits[-4:] if len(digits) >= 4 else None


def _norm(name: str) -> str:
    return " ".join(name.lower().split())


def _days(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


def is_sweep(leg: Leg) -> bool:
    """An SBI `SWEEP TFR DR` debit. No reverse-sweep label has been seen, so no credit is one, and
    `DEP TFR` / `WDL TFR` are ordinary transfers, not deposit money."""
    return leg.direction == "debit" and _SWEEP.search(" ".join(leg.narration.upper().split())) is not None


def sweep_reason() -> Reason:
    return Reason("sweep", "SBI auto sweep: this debit moves money to your own term deposit.", 0)


def _own(leg: Leg, other_account_no: str | None, ident: Identity) -> Reason | None:
    """Evidence on one row that the other side is the user: the first of own VPA, own name, and the
    other account's number."""
    side = leg.direction.capitalize()
    n = parse(leg.narration)
    if n.vpa is not None and n.vpa in ident.vpas:
        return Reason("own_vpa", f"{side} narration names your own UPI ID.", _EVIDENCE)
    if n.name is not None and _norm(n.name) in ident.names:
        return Reason("own_name", f"{side} narration names one of your own names.", _EVIDENCE)
    words = n.text.lower().split()
    for alias in ident.names:
        a = alias.split()
        if len(a) >= _MIN_WORDS_IN_TEXT and any(words[i:i + len(a)] == a for i in range(len(words) - len(a) + 1)):
            return Reason("own_name", f"{side} narration names one of your own names.", _EVIDENCE)
    mine, theirs = _last4(n.account_no), _last4(other_account_no)
    if mine is not None and mine == theirs:
        return Reason("own_account", f"{side} narration gives the other account's number.", _EVIDENCE)
    return None


def reasons_for(d: Leg, c: Leg, ident: Identity) -> tuple[Reason, ...]:
    """Why this debit and credit may be one transfer, for display. Never fails: a pair the user linked by
    hand is explained the same way, just with fewer points."""
    out = [Reason("amount", "Same amount.", _AMOUNT)]
    gap = _days(d.txn_date, c.txn_date)
    when = "Same day." if gap == 0 else f"{gap} day{'s' if gap != 1 else ''} apart."
    out.append(Reason("date", when, _DATE_POINTS.get(gap, 0)))
    for r in (_own(d, c.account_no, ident), _own(c, d.account_no, ident)):
        if r is not None:
            out.append(r)
    if d.channel is not None and d.channel == c.channel:
        out.append(Reason("channel", f"Both rows are {d.channel}.", _SAME_CHANNEL))
    return tuple(out)


def _score(reasons: Iterable[Reason]) -> int:
    return max(0, min(100, sum(r.points for r in reasons)))


def candidate(d: Leg, c: Leg, ident: Identity) -> Match | None:
    """The pair as a suggestion, or None when it breaks a rule: a debit and a credit, in different accounts,
    the same amount, within 3 days, not cash or card rows, and with evidence the money is the user's own."""
    if d.direction != "debit" or c.direction != "credit" or d.account_id == c.account_id:
        return None
    if d.amount_paise != c.amount_paise or (d.channel in NOT_ACCOUNT_TO_ACCOUNT) or (c.channel in NOT_ACCOUNT_TO_ACCOUNT):
        return None
    gap = _days(d.txn_date, c.txn_date)
    if gap > MAX_DAYS:
        return None
    reasons = reasons_for(d, c, ident)
    if not any(r.code in ("own_name", "own_vpa", "own_account") for r in reasons):
        return None
    return Match(d.id, c.id, _score(reasons), gap, reasons)


def find_pairs(debits: Iterable[Leg], credits: Iterable[Leg], ident: Identity,
               rejected: set[tuple[int, int]]) -> list[Match]:
    """One-to-one suggestions, best first. `rejected` holds (debit id, credit id) pairs the user turned down.
    A row that fits several partners gets the best one (closest date, then lowest ids) and every pair that
    shares a row with another candidate loses points and says so, so the user sees the doubt."""
    by_amount: dict[int, list[Leg]] = defaultdict(list)
    for c in credits:
        by_amount[c.amount_paise].append(c)
    found: list[Match] = []
    for d in debits:
        for c in by_amount.get(d.amount_paise, ()):
            if (d.id, c.id) not in rejected and (m := candidate(d, c, ident)) is not None:
                found.append(m)
    per_debit = Counter(m.debit_id for m in found)
    per_credit = Counter(m.credit_id for m in found)
    ranked: list[Match] = []
    for m in found:
        rivals = per_debit[m.debit_id] - 1 + per_credit[m.credit_id] - 1
        if rivals:
            note = Reason("rivals", f"{rivals} other row{'s' if rivals != 1 else ''} could also match.",
                          _RIVAL * min(rivals, 2))
            reasons = (*m.reasons, note)
            m = Match(m.debit_id, m.credit_id, _score(reasons), m.days_apart, reasons)
        ranked.append(m)
    ranked.sort(key=lambda m: (-m.score, m.days_apart, m.debit_id, m.credit_id))
    used_d: set[int] = set()
    used_c: set[int] = set()
    out: list[Match] = []
    for m in ranked:
        if m.debit_id not in used_d and m.credit_id not in used_c:
            used_d.add(m.debit_id)
            used_c.add(m.credit_id)
            out.append(m)
    return out
