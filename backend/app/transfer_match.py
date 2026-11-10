"""Transfer matching: which pairs of rows may be one movement of the user's own money.

Pure functions, no database. A pair is a debit in one account and a credit of the same amount in another
within 3 days, and it is offered only with evidence that the money is the user's own: a confirmed own
name or VPA in a narration, or the other account's number. Amount and date alone are not enough, since
unrelated round-sum payments often line up. The matcher only suggests; the user confirms.
"""

import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from app.narration import Narration, parse

MAX_DAYS = 3
NOT_ACCOUNT_TO_ACCOUNT = frozenset({"ATM", "CDM", "CASH", "POS"})  # cash and card rows never pair bank to bank
CASH_IN_CHANNELS = frozenset({"CDM", "CASH"})  # cash deposit machine, cash deposit at the counter
_DATE_POINTS ={0: 25, 1: 20, 2: 10, 3: 5}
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
    code: str  # amount | date | own_name | own_vpa | own_account | channel | rivals | sweep | cash | manual | one_sided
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


@lru_cache(maxsize=262_144)
def parse_cached(narration: str) -> Narration:
    """A row is in many candidate pairs and a narration repeats across rows, so each is read once."""
    return parse(narration)


def _ordinal(iso: str) -> int | None:
    """The day number of an ISO date; None for text that is not a real date (the schema only checks its shape)."""
    try:
        return date.fromisoformat(iso).toordinal()
    except ValueError:
        return None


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


def is_cash_out(leg: Leg) -> bool:
    """An ATM withdrawal: money leaves the account as cash in the user's pocket."""
    return leg.direction == "debit" and leg.channel == "ATM"


def is_cash_in(leg: Leg) -> bool:
    """A cash deposit, at a CDM or the counter: cash from the user's pocket goes into the account."""
    return leg.direction == "credit" and leg.channel in CASH_IN_CHANNELS


def cash_reason(out: bool) -> Reason:
    if out:
        return Reason("cash", "ATM withdrawal: this debit may be cash moved to your cash account.", 0)
    return Reason("cash", "Cash deposit: this credit may be cash moved in from your cash account.", 0)


def _named(leg: Leg, n: Narration, ident: Identity) -> Reason | None:
    """The row's narration names the user: an own VPA, else an own name."""
    side = leg.direction.capitalize()
    if n.vpa is not None and n.vpa in ident.vpas:
        return Reason("own_vpa", f"{side} narration names your own UPI ID.", _EVIDENCE)
    if n.name is not None and _norm(n.name) in ident.names:
        return Reason("own_name", f"{side} narration names one of your own names.", _EVIDENCE)
    words = n.text.lower().split()
    for alias in ident.names:
        a = alias.split()
        if len(a) >= _MIN_WORDS_IN_TEXT and any(words[i:i + len(a)] == a for i in range(len(words) - len(a) + 1)):
            return Reason("own_name", f"{side} narration names one of your own names.", _EVIDENCE)
    return None


def _could_be_evidence(leg: Leg, ident: Identity) -> bool:
    """Whether the row can be evidence on its own: it names the user, or it gives an account number to compare."""
    n = parse_cached(leg.narration)
    return n.account_no is not None or _named(leg, n, ident) is not None


def _own(leg: Leg, other_account_no: str | None, ident: Identity) -> Reason | None:
    """Evidence on one row that the other side is the user: the first of own VPA, own name, and the
    other account's number."""
    n = parse_cached(leg.narration)
    if (named := _named(leg, n, ident)) is not None:
        return named
    side = leg.direction.capitalize()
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


def pair_score(d: Leg, c: Leg, ident: Identity) -> int:
    """The score of a debit and a credit as `candidate` would give it, for a pair that has no evidence and so is
    not a candidate: what the amount, the days apart and the channel come to."""
    return _score(reasons_for(d, c, ident))


def _fits(d: Leg, c: Leg) -> bool:
    """Every rule but evidence: a debit and a credit, in different accounts, the same amount, within 3 days,
    not cash or card rows."""
    if d.direction != "debit" or c.direction != "credit" or d.account_id == c.account_id:
        return False
    if d.amount_paise != c.amount_paise or (d.channel in NOT_ACCOUNT_TO_ACCOUNT) or (c.channel in NOT_ACCOUNT_TO_ACCOUNT):
        return False
    return _days(d.txn_date, c.txn_date) <= MAX_DAYS


def candidate(d: Leg, c: Leg, ident: Identity) -> Match | None:
    """The pair as a suggestion, or None when it breaks a rule: it must fit (see `_fits`) and have evidence
    that the money is the user's own."""
    if not _fits(d, c):
        return None
    gap = _days(d.txn_date, c.txn_date)
    reasons = reasons_for(d, c, ident)
    if not any(r.code in ("own_name", "own_vpa", "own_account") for r in reasons):
        return None
    return Match(d.id, c.id, _score(reasons), gap, reasons)


class _Index:
    """Legs with a real date, by amount and then date, to fetch the ones within MAX_DAYS of another leg."""

    def __init__(self, legs: Iterable[Leg]) -> None:
        by_amount: dict[int, list[tuple[int, int, Leg]]] = defaultdict(list)
        for leg in legs:
            if (day := _ordinal(leg.txn_date)) is not None:
                by_amount[leg.amount_paise].append((day, leg.id, leg))
        self.legs: list[Leg] = []
        self._days: dict[int, list[int]] = {}
        self._legs: dict[int, list[Leg]] = {}
        for amount, group in by_amount.items():
            group.sort(key=lambda g: (g[0], g[1]))
            self._days[amount] = [g[0] for g in group]
            self._legs[amount] = [g[2] for g in group]
            self.legs.extend(self._legs[amount])

    def window(self, leg: Leg) -> list[Leg]:
        """The legs of the same amount within MAX_DAYS of `leg`'s date; none when its date is not real."""
        days = self._days.get(leg.amount_paise)
        day = _ordinal(leg.txn_date)
        if not days or day is None:
            return []
        return self._legs[leg.amount_paise][bisect_left(days, day - MAX_DAYS):bisect_right(days, day + MAX_DAYS)]


def find_pairs(debits: Iterable[Leg], credits: Iterable[Leg], ident: Identity,
               rejected: set[tuple[int, int]]) -> list[Match]:
    """One-to-one suggestions, best first. `rejected` holds (debit id, credit id) pairs the user turned down.
    A row that fits several partners gets the best one (closest date, then lowest ids) and every pair that
    shares a row with another candidate loses points and says so, so the user sees the doubt."""
    # Rows by amount, in date order, so a row meets only the opposite rows inside its 3-day window. A pair is
    # compared only when one of its rows could be evidence, which keeps a large history cheap.
    d_index, c_index = _Index(debits), _Index(credits)
    pairs: dict[tuple[int, int], tuple[Leg, Leg]] = {}
    for d in d_index.legs:
        if _could_be_evidence(d, ident):
            for c in c_index.window(d):
                pairs[(d.id, c.id)] = (d, c)
    for c in c_index.legs:
        if _could_be_evidence(c, ident):
            for d in d_index.window(c):
                pairs[(d.id, c.id)] = (d, c)
    found: list[Match] = []
    for key, (d, c) in pairs.items():
        if key not in rejected and (m := candidate(d, c, ident)) is not None:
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


def near_misses(debits: Iterable[Leg], credits: Iterable[Leg], ident: Identity,
                rejected: set[tuple[int, int]]) -> list[tuple[Leg, Leg]]:
    """Pairs that meet every rule except evidence: what the matcher cannot offer and the user may still
    call a transfer. A pair the user rejected is not one. Every pair is listed, so a row with several
    partners is in several; ordered by debit id, then credit id."""
    c_index = _Index(credits)
    out: list[tuple[Leg, Leg]] = []
    for d in _Index(debits).legs:
        for c in c_index.window(d):
            if (d.id, c.id) not in rejected and _fits(d, c) and candidate(d, c, ident) is None:
                out.append((d, c))
    out.sort(key=lambda pair: (pair[0].id, pair[1].id))
    return out
