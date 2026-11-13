"""Money as integer paise. Cell text and numbers go through Decimal once; nothing is added as float."""
import re
from decimal import Decimal

MAX_PAISE = 10**13  # 10,000 crore rupees: past any account, and far below what SQLite or JSON hold exactly
EMPTY = {"", "-", "–", "—", "nil"}
_TEXT = re.compile(r"(-?)\s*(\d+(?:\.\d+)?|\.\d+)\s*(CR|DR)?\.?", re.I)  # ".00" is an amount: Axis prints zero so


class MoneyError(ValueError):
    pass


def to_paise(v):
    """Cell value -> signed integer paise, or None when the cell is empty.

    Handles numbers, '1,23,456.78', '₹', 'INR', and a trailing CR/DR, bare or in brackets (DR is negative, as in a
    balance column). More than two significant decimals (e.g. '171703.170' is fine, '1.005' is not)
    raises MoneyError instead of rounding, and so does an amount above `MAX_PAISE`.
    """
    if v is None:
        return None
    if isinstance(v, bool):
        raise MoneyError(f"not an amount: {v!r}")
    if isinstance(v, int):
        d = Decimal(v)
    elif isinstance(v, float):
        if v != v:
            return None
        d = Decimal(repr(v))
    elif isinstance(v, Decimal):
        d = v
    else:
        s = re.sub(r"\bINR\b|\bRs\.?|₹", "", str(v).replace(",", ""), flags=re.I).strip()
        s = re.sub(r"\((CR|DR)\)", r" \1", s, flags=re.I)  # "123.45(Dr)", as Union Bank prints it
        if s.lower() in EMPTY:
            return None
        m = _TEXT.fullmatch(s)
        if not m:
            raise MoneyError(f"not an amount: {v!r}")
        d = Decimal(m.group(2))
        if m.group(1) or (m.group(3) or "").upper() == "DR":
            d = -d
    if not d.is_finite() or abs(d) > MAX_PAISE // 100:
        raise MoneyError("amount is past any account")
    paise = d * 100
    if paise != paise.to_integral_value():
        raise MoneyError(f"more than two decimals: {v!r}")
    return int(paise)


def fmt(paise):
    """12345678 -> '1,23,456.78' (Indian grouping)."""
    sign = "-" if paise < 0 else ""
    whole, frac = divmod(abs(paise), 100)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return f"{sign}{s}.{frac:02d}"


def plain(paise):
    """12345678 -> '123456.78': no grouping, so a spreadsheet reads it as a number."""
    whole, frac = divmod(abs(paise), 100)
    return f"{'-' if paise < 0 else ''}{whole}.{frac:02d}"
