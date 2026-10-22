"""Statement header: holder name, masked account number, period and an SBI MOD balance.

A bank profile (backend/banks/*.yaml) lists regexes under `header:`. They are tried, case-insensitively,
on the text of the header block: every line of every cell, and each cell joined to the one beside it
(a label and its value sit in two cells in some layouts). The first match that passes the field's
check wins. A field that is not found is None; nothing is guessed. The full account number never
leaves this module: only the last four digits are kept.
"""
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime

from .money import MoneyError, to_paise

FIELDS = ("holder", "account_no", "period", "mod_balance", "mod_date")
GROUPS = {"holder": 1, "account_no": 1, "period": 2, "mod_balance": 1, "mod_date": 1}
HOLDER = re.compile(r"[A-Za-z][A-Za-z .'/&-]{1,99}")  # no digits, '@' or ':', so an address or email is refused
NUMBER = re.compile(r"[0-9Xx*]{4,}")


@dataclass(frozen=True)
class Header:
    holder_name: str | None = None
    account_no_masked: str | None = None  # X's then the last four digits; None when fewer than four digits show
    period_from: str | None = None  # ISO dates, as printed in the header
    period_to: str | None = None
    mod_balance_paise: int | None = None  # SBI "MOD Bal"; set together with its date
    mod_balance_date: str | None = None


@dataclass(frozen=True)
class HeaderSpec:
    dates: tuple[str, ...] = ()  # strptime formats of the dates in the header block
    holder: tuple[str, ...] = ()
    account_no: tuple[str, ...] = ()
    period: tuple[str, ...] = ()
    mod_balance: tuple[str, ...] = ()
    mod_date: tuple[str, ...] = ()


def parse_spec(raw: object, where: str) -> HeaderSpec:
    """The `header:` block of a profile; a bad regex or an unknown key fails when profiles load."""
    if raw is None:
        return HeaderSpec()
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: header must be a mapping")
    unknown = sorted(set(raw) - set(FIELDS) - {"dates"})
    if unknown:
        raise ValueError(f"{where}: unknown header keys {unknown}")
    values: dict[str, tuple[str, ...]] = {}
    for key, patterns in raw.items():
        if not isinstance(patterns, list) or not all(isinstance(p, str) for p in patterns):
            raise ValueError(f"{where}: header.{key} must be a list of strings")
        if key in GROUPS:
            for p in patterns:
                try:
                    groups = re.compile(p, re.I).groups
                except re.error as e:
                    raise ValueError(f"{where}: header.{key} is not a valid regex: {e}") from None
                if groups < GROUPS[key]:
                    raise ValueError(f"{where}: header.{key} pattern needs {GROUPS[key]} capture group(s): {p}")
        values[key] = tuple(patterns)
    return HeaderSpec(**values)


def _candidates(rows: Sequence[Sequence[str]]) -> Iterator[str]:
    """Each line of each cell, then each cell joined to its right-hand neighbour, row by row."""
    for row in rows:
        cells = [" ".join(c.split()) for c in row if c.strip()]
        for cell in row:
            for line in cell.splitlines():
                if line.strip():
                    yield " ".join(line.split())
        for a, b in zip(cells, cells[1:]):
            yield f"{a} {b}"


def _search(patterns: Sequence[str], rows: Sequence[Sequence[str]]) -> Iterator[re.Match[str]]:
    for text in _candidates(rows):
        for p in patterns:
            m = re.search(p, text, re.I)
            if m:
                yield m


def _iso(text: str, formats: Sequence[str]) -> str | None:
    for f in formats:
        try:
            return datetime.strptime(text.strip(), f).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _holder(spec: HeaderSpec, rows: Sequence[Sequence[str]]) -> str | None:
    for m in _search(spec.holder, rows):
        name = " ".join(m.group(1).split()).strip(" .-")
        if HOLDER.fullmatch(name):
            return name
    return None


def _account(spec: HeaderSpec, rows: Sequence[Sequence[str]]) -> str | None:
    for m in _search(spec.account_no, rows):
        value = m.group(1)
        if NUMBER.fullmatch(value) and value[-4:].isdigit():
            return "X" * (len(value) - 4) + value[-4:]
    return None


def _period(spec: HeaderSpec, rows: Sequence[Sequence[str]]) -> tuple[str | None, str | None]:
    for m in _search(spec.period, rows):
        start, end = _iso(m.group(1), spec.dates), _iso(m.group(2), spec.dates)
        if start and end and start <= end:
            return start, end
    return None, None


def _mod(spec: HeaderSpec, rows: Sequence[Sequence[str]]) -> tuple[int | None, str | None]:
    """The balance and the date it is as of; one without the other is no use, so both or neither."""
    paise = None
    for m in _search(spec.mod_balance, rows):
        try:
            paise = to_paise(m.group(1))
        except MoneyError:
            continue
        if paise is not None:
            break
    asof = next((d for m in _search(spec.mod_date, rows) if (d := _iso(m.group(1), spec.dates))), None)
    return (paise, asof) if paise is not None and asof else (None, None)


def read_header(rows: Sequence[Sequence[str]], spec: HeaderSpec) -> Header:
    """`rows` are the cells (or, for a PDF, the gap-separated pieces) of each line above the column header."""
    start, end = _period(spec, rows)
    paise, asof = _mod(spec, rows)
    return Header(_holder(spec, rows), _account(spec, rows), start, end, paise, asof)
