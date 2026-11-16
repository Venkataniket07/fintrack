"""Narration cleanup: channel, counterparty name and alias keys from one statement narration.

Pure functions. HDFC separates fields with '-'
(`UPI-<name>-<vpa>-<ifsc>-<rrn>-<note>`); Indian Bank and SBI with '/' (SBI NEFT with '*'). The
reference may come before the name (IMPS, SBI UPI) or after it, but a free-text note always comes
after the VPA or masked account number, so nothing past those is read as a name.
"""

import re
from dataclasses import dataclass

MAX_NARRATION = 1000  # no bank writes more; the rest of a longer one is never read, so work stays bounded
RAILS = ("UPI", "IMPS", "NEFT", "RTGS")  # field layouts with a counterparty and a free-text note
# Tried in order. Rails first: a note or remark may say "ATM" or "cash", the rail word is the bank's.
_CHANNELS = (
    ("UPI", r"(?<![A-Z])UPI(?![A-Z])"),
    ("IMPS", r"(?<![A-Z])IMPS(?![A-Z])"),
    ("NEFT", r"(?<![A-Z])NEFT(?![A-Z])"),
    ("RTGS", r"(?<![A-Z])RTGS(?![A-Z])"),
    ("NACH", r"(?<![A-Z])(?:N?ACH|ACHDR|ACHCR)(?![A-Z])"),
    ("CDM", r"(?<![A-Z])CDM(?![A-Z])"),  # cash deposit machine
    ("CASH", r"(?<![A-Z])(?:CSH|CASH) ?DEP(?![A-Z])"),  # cash deposit at the counter
    ("ATM", r"^(?:ATW|NWD|EAW)-|(?<![A-Z])ATM ?(?:WDL|CASH)(?![A-Z])"),  # not "ATMCard AMC", a card fee
    ("POS", r"^POS[ -]"),
)
CHANNELS = tuple(c for c, _ in _CHANNELS)
_CHANNEL_RX = tuple((c, re.compile(p)) for c, p in _CHANNELS)

_INR = re.compile(r"(?<![A-Z])INR(?![A-Z])")  # the amount columns' token leaking into the text
_TXN_AMT = re.compile(r"TXN AMT\.?[\d,. ]*CHARGES\.?[\d,. ]*")  # an amount inside the narration
_ACH_SIDE = re.compile(r"(?<![A-Z])ACH ([DC])(?![A-Z])")  # HDFC "ACH D-" is one word, like SBI "ACHDr"
_IFSC = re.compile(r"(?<![A-Z0-9])[A-Z]{4}0[A-Z0-9]{6}")  # also when glued to the next word
_VPA = re.compile(r"[A-Z0-9._-]{1,64}@[A-Z][A-Z0-9.]*")  # bounded: an open-ended run is rescanned from every start
# A UPI ID the bank cut short before the "@" (`SHOPSERVICES.BI MANDATE`): a handle, a dot, then more text.
_CUT_VPA = re.compile(r"^[A-Z0-9]{4,}\.[A-Z0-9]")
_SUFFIXED_VPA = re.compile(r"^\d{1,3}@")  # the cut-off tail of `<number>-2@bank`
_MIN_HANDLE_DIGITS = 4  # the number before the suffix: a phone, not a stray digit
_MASK = re.compile(r"(?<![A-Z0-9])X{2,}(\d*)(?![A-Z0-9])")
_DASH_LAYOUT = re.compile(r"^[A-Z][A-Z ]{1,11}-")  # HDFC: UPI-, IMPS-, NEFT CR-, ACHD-, ATW-
_POS = re.compile(r"^POS[ -]\S{0,64}\d\S{0,64}[ -](.+)$")  # the terminal or card token; bounded against backtracking
_BANK_CODE = re.compile(r"[A-Z]{4}")
_NON_WORD = re.compile(r"[^A-Z0-9&]+")
# Labels around a name ("DEP TFR", "NEFT CR", "TRANSFER TO"); trimmed from its ends only.
_LABELS = {"UPI", "IMPS", "NEFT", "RTGS", "NACH", "ACH", "ACHDR", "ACHCR", "CR", "DR", "P2A", "P2M", "MMT",
           "DEP", "WDL", "TFR", "DEBIT", "CREDIT", "TRANSFER", "TO", "FROM", "BY"}
_MIN_ACCOUNT_DIGITS = 4  # SBI shows 3 (`XX001`): too few to identify anyone


@dataclass(frozen=True)
class Narration:
    channel: str | None  # one of CHANNELS
    name: str | None  # counterparty, cleaned and title-cased; None when the narration names none
    vpa: str | None  # lower case
    account_no: str | None  # the other party's masked account number, upper case
    text: str  # the whole narration cleaned: no INR, IFSC, VPA, masked or reference numbers, amounts


def _rejoin_suffixed_vpa(fields: list[str]) -> list[str]:
    """`<number>-2@bank` is one UPI ID (a second handle on a number), and splitting on '-' cut it to `2@bank`,
    which would be shared by everyone with such a handle. A user part of 1-3 digits is no UPI ID alone, so it
    takes the number before it. A phone field before a whole ID (`9000000001-person1@ybl`) is left alone."""
    out: list[str] = []
    for f in fields:
        if _SUFFIXED_VPA.match(f) and len(out) > 1 and len(out[-1]) >= _MIN_HANDLE_DIGITS and out[-1].isdigit():
            f = f"{out.pop()}-{f}"
        out.append(f)
    return out


def is_cut_vpa(vpa: str) -> bool:
    """A UPI ID of only a short number before the '@', which no bank issues: what the old dash split left of
    `<number>-2@bank`."""
    return _SUFFIXED_VPA.match(vpa) is not None


def _fields(u: str) -> list[str]:
    if _DASH_LAYOUT.match(u):
        return _rejoin_suffixed_vpa([f.strip() for f in u.split("-")])
    out: list[str] = []
    for f in re.split(r"[/*]", u):
        out.extend([f] if "@" in f else f.split("-"))  # SBI IMPS `<name>-XX001-<bank>`; a VPA may hold '-'
    return [f.strip() for f in out]


def _words(field: str) -> list[str]:
    f = _MASK.sub(" ", _IFSC.sub(" ", _VPA.sub(" ", field)))
    words = _NON_WORD.sub(" ", f).split()
    return [w for w in words if not w.isdigit() and sum(map(str.isdigit, w)) < 4]  # refs, phones


def _clean_name(words: list[str]) -> str:
    words = list(words)
    while words and words[0] in _LABELS:
        words.pop(0)
    while words and words[-1] in _LABELS:
        words.pop()
    return " ".join(w.capitalize() for w in words)


def _name(fields: list[str], field_words: list[list[str]], spans: bool) -> str | None:
    """The first name-like field, or in the `UPI-` layout the run of them (a name can span fields)."""
    parts: list[str] = []
    after_rail = False
    for f, words in zip(fields, field_words):
        if "@" in f or _MASK.search(f) or (parts and _CUT_VPA.match(f)):
            break
        bank_code = after_rail and _BANK_CODE.fullmatch(f)  # `/NEFT/<bank code>/` before the name
        after_rail = f in RAILS
        cleaned = "" if bank_code else _clean_name(words)
        if cleaned:
            parts.append(cleaned)
            if not spans:
                break
        elif parts:
            break
    return " ".join(parts) or None


def parse(narration: str) -> Narration:
    u = _ACH_SIDE.sub(r"ACH\1R", " ".join(narration[:MAX_NARRATION].upper().split()))
    channel = next((c for c, rx in _CHANNEL_RX if rx.search(u)), None)
    u = _TXN_AMT.sub(" ", _INR.sub(" ", u)).strip()
    fields = _fields(u)
    vpa = next((m.group(0).lower() for f in fields if (m := _VPA.search(f))), None)
    account_no = next((m.group(0) for f in fields
                       if (m := _MASK.search(f)) and len(m.group(1)) >= _MIN_ACCOUNT_DIGITS), None)
    field_words = [_words(f) for f in fields]  # once: the name and the text both read them
    name = None
    if channel in RAILS or channel == "NACH":
        name = _name(fields, field_words, spans=u.startswith("UPI-"))
    elif channel == "POS" and (m := _POS.match(u)):
        name = _clean_name(_words(m.group(1))) or None
    text = " ".join(w for ws in field_words for w in ws)
    return Narration(channel, name, vpa, account_no, text)
