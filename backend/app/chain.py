"""Which way a statement's rows run, found from the running balance (pure functions, no I/O).

Dates give the direction of a file that spans days. They cannot order rows that share a date, and say
nothing about a file of one day. The balance does: each row's balance is the row before it, plus its
credit, minus its debit. So a row is an edge from the balance it started at to the balance it left, and
the true order of a day is a path through those edges that uses every one.

Nothing here changes a value. A file that is already a chain keeps its order; a day that can be made a
chain is put in order; one that cannot is left as written, so its breaks are reported where the bank put
them and a bad day does not make the days around it look bad.
"""
from collections import deque
from collections.abc import Sequence

MAX_STARTS = 8  # balances tried as the start of the first day, which has nothing before it


def breaks(order: Sequence[int], deltas: Sequence[int], balances: Sequence[int | None],
           opening: int | None = None) -> list[int]:
    """The rows (file positions) whose balance does not follow the row before them in `order`. A row without
    a balance is skipped. `deltas` are credit minus debit, in paise."""
    out: list[int] = []
    prev = opening
    for i in order:
        bal = balances[i]
        if bal is None:
            continue
        if prev is not None and prev + deltas[i] != bal:
            out.append(i)
        prev = bal
    return out


def chronological(dates: Sequence[str], deltas: Sequence[int], balances: Sequence[int | None]) -> list[int]:
    """File positions, oldest first. `dates` are ISO text. A file running newest first is read backwards;
    when the balance still does not chain, the rows of each day are put in the order that does."""
    base = list(range(len(dates)))
    if len(base) < 2:
        return base
    if dates[0] > dates[-1]:
        base.reverse()
    if not breaks(base, deltas, balances):
        return base
    fixed = _by_day(base, dates, deltas, balances)
    return fixed if len(breaks(fixed, deltas, balances)) < len(breaks(base, deltas, balances)) else base


def _by_day(order: list[int], dates: Sequence[str], deltas: Sequence[int],
            balances: Sequence[int | None]) -> list[int]:
    out: list[int] = []
    last: int | None = None  # the balance the previous day ended on
    i = 0
    while i < len(order):
        j = i
        while j < len(order) and dates[order[j]] == dates[order[i]]:
            j += 1
        day = order[i:j]
        known = {k: v for k in day if (v := balances[k]) is not None}
        if len(day) > 1 and len(known) == len(day) and breaks(day, deltas, balances, last):
            day = (_path(day, known, deltas, last) or _path(day, known, deltas, None)
                   or _less_broken(day, _ends(order, dates, j), last, deltas, balances))
        out += day
        for k in day:
            if balances[k] is not None:
                last = balances[k]
        i = j
    return out


def _ends(order: list[int], dates: Sequence[str], start: int) -> list[int]:
    """The first and last row of the day that begins at `order[start]` (none past the end)."""
    if start >= len(order):
        return []
    end = start
    while end + 1 < len(order) and dates[order[end + 1]] == dates[order[start]]:
        end += 1
    return list(dict.fromkeys((order[start], order[end])))


def _less_broken(day: list[int], ends: list[int], last: int | None, deltas: Sequence[int],
                 balances: Sequence[int | None]) -> list[int]:
    """A day no order can chain (a balance in it is wrong): keep it as it is, or turn it round when that
    leaves fewer rows out of line, counting the row after it (`ends`: either end of the next day, which
    is not in order yet). The wrong balance is then reported, not the days around it."""
    def cost(rows: list[int]) -> int:
        return min(len(breaks(rows + [e], deltas, balances, last)) for e in ends) if ends else len(
            breaks(rows, deltas, balances, last))

    turned = day[::-1]
    return turned if cost(turned) < cost(day) else day


def _path(day: list[int], balance: dict[int, int], deltas: Sequence[int], prev: int | None) -> list[int] | None:
    """The rows of one day in an order that chains, or None. Each row runs from `balance - delta` to
    `balance`; this is an Eulerian trail over those balances (Hierholzer), starting at `prev` when the day
    before is known. Rows that fit equally well keep their file order."""
    start_of = {k: balance[k] - deltas[k] for k in day}
    starts = _starts(day, start_of, balance) if prev is None else [prev]
    for start in starts[:MAX_STARTS]:
        trail = _trail(day, start_of, balance, start)
        if trail is not None:
            return trail
    return None


def _starts(day: list[int], start_of: dict[int, int], balance: dict[int, int]) -> list[int]:
    """Balances a day can begin at: where the rows leave one more time than they arrive, then any."""
    net: dict[int, int] = {}
    for k in day:
        net[start_of[k]] = net.get(start_of[k], 0) + 1
        net[balance[k]] = net.get(balance[k], 0) - 1
    entry = [b for b, n in net.items() if n == 1]
    return entry + [b for b in dict.fromkeys(start_of[k] for k in day) if b not in entry]


def _trail(day: list[int], start_of: dict[int, int], balance: dict[int, int], start: int) -> list[int] | None:
    leaving: dict[int, deque[int]] = {}
    for k in day:
        leaving.setdefault(start_of[k], deque()).append(k)
    stack: list[tuple[int, int | None]] = [(start, None)]
    trail: list[int] = []
    while stack:
        node, via = stack[-1]
        queue = leaving.get(node)
        if queue:
            k = queue.popleft()
            stack.append((balance[k], k))
        else:
            stack.pop()
            if via is not None:
                trail.append(via)
    trail.reverse()
    if len(trail) != len(day) or start_of[trail[0]] != start:
        return None
    if any(balance[a] != start_of[b] for a, b in zip(trail, trail[1:])):
        return None  # Hierholzer gives a trail only from a valid start
    return trail
