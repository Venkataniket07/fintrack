"""Preview of one statement file: parse it, run the checks and match it to an account. Writes nothing.

The parsed rows are held in memory under a random token (limits in app.config) so the commit
can store exactly what the user saw. The PDF password is used for the parse and never kept. The held
entry keeps the file bytes, because the commit stores the original file.
"""

import logging
import re
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import PureWindowsPath

import pandas as pd

from app import chain, checks, config, isolated, parsers, sheets
from app.dedupe import file_hash
from app.header import Header
from app.repo import accounts, transactions
from app.repo.accounts import Account
from app.repo.db import Connection
from app.repo.transactions import ImportRef, NewTxn

log = logging.getLogger(__name__)

PROFILE_CONFIDENCE = 90  # coarse: a bank profile matched the columns and the bank's own text
KEYWORD_CONFIDENCE = 50  # only a bank name in the header text, no profile
STORED_FLAGS = transactions.ROW_FLAGS  # what transaction.flags may hold
STATEMENT_KINDS = ("savings", "current", "credit_card")  # accounts a bank statement can belong to


class PreviewError(Exception):
    """The message is shown to the user; `code` lets the UI react."""
    code = "unreadable"


class FileTooLarge(PreviewError):
    code = "file_too_large"


class TooManyPages(PreviewError):
    code = "too_many_pages"


class TooManyRows(PreviewError):
    code = "too_many_rows"


class Busy(PreviewError):
    code = "busy"


class Cancelled(PreviewError):
    code = "cancelled"


class UnsupportedFile(PreviewError):
    code = "unsupported_file"


class EncryptedSpreadsheet(PreviewError):
    code = "encrypted_workbook"


class Unreadable(PreviewError):
    code = "unreadable"


class NoTransactions(PreviewError):
    code = "no_transactions"


class NoText(PreviewError):
    code = "no_text"


class UnknownBank(PreviewError):
    code = "unknown_bank"


class PreviewExpired(PreviewError):
    code = "preview_expired"


@dataclass(frozen=True)
class RowBreak:
    row: int  # 1-based, in file order
    txn_date: str
    debit_paise: int
    credit_paise: int
    balance_paise: int | None


@dataclass(frozen=True)
class FooterCheck:
    name: str  # "footer debits", "footer closing", ...
    ok: bool
    expected: int  # what the bank printed (paise, or a count)
    got: int  # what the parsed rows give


@dataclass(frozen=True)
class Balance:
    status: str  # pass | fail | not_run
    breaks: tuple[RowBreak, ...]  # rows where previous balance +/- amount != balance
    footer: tuple[FooterCheck, ...]
    unreadable: tuple[str, ...]  # rows the parser could not read, as text
    problem_count: int  # breaks + failed footer checks + unreadable rows; above 0 whenever status is fail


@dataclass(frozen=True)
class Totals:
    debit_paise: int
    credit_paise: int
    debit_count: int
    credit_count: int
    opening_paise: int | None
    closing_paise: int | None


@dataclass(frozen=True)
class NewAccount:
    kind: str
    name: str
    bank: str
    account_no_masked: str | None
    parent_account_id: int | None  # a MOD deposit: the savings account it sweeps from; None = the account of this import


@dataclass(frozen=True)
class Candidate:
    account_id: int
    name: str
    account_no_masked: str | None
    rows_duplicate: int  # rows of this file that account already has


@dataclass(frozen=True)
class AccountChoice:
    status: str  # matched | choose | proposed | needs_bank
    account_id: int | None  # set when matched
    candidates: tuple[Candidate, ...]  # existing accounts the user may pick
    proposal: NewAccount | None  # a new account, offered unless matched


@dataclass(frozen=True)
class DepositChoice:
    account_id: int | None  # an existing deposit under the matched account
    proposal: NewAccount | None  # else a new one
    balance_paise: int  # the MOD balance printed in the header: a dated snapshot only
    balance_date: str
    ambiguous: bool = False  # two or more deposits under the account: the balance covers all of them, so none gets it


@dataclass(frozen=True)
class Preview:
    token: str
    file_name: str
    file_type: str
    file_size: int
    file_hash: str
    bank: str | None
    bank_source: str  # detected | user
    bank_confidence: int | None
    known_banks: tuple[str, ...]
    holder_name: str | None
    account_no_masked: str | None
    period_from: str
    period_to: str
    rows: int
    totals: Totals
    footer: dict[str, int]  # figures the bank printed: opening, debits, credits, closing, dr_count, cr_count
    balance: Balance
    account: AccountChoice
    deposit: DepositChoice | None
    rows_new: int | None  # None while the account is not decided
    rows_duplicate: int | None
    already_imported: ImportRef | None  # an active import of exactly this file
    layout_changed: str | None = None  # a bank no profile could read, but whose name the header carries


@dataclass(frozen=True)
class Held:
    """What the commit needs. Rows are oldest first."""
    token: str
    created: float
    owner: str | None  # the session that made it
    layout_changed: str | None
    file_name: str
    file_type: str
    file_size: int
    file_hash: str
    data: bytes = field(repr=False)
    detected_bank: str | None
    txns: tuple[NewTxn, ...]
    flags: tuple[tuple[str, ...], ...]  # per row, from STORED_FLAGS
    file_rows: tuple[int, ...]  # per held row, its 1-based row in the file (a newest-first file runs backwards)
    header: Header
    footer: dict[str, int]
    totals: Totals
    balance: Balance
    period_from: str
    period_to: str


def clock() -> float:
    """Tests replace this."""
    return time.monotonic()


_lock = threading.Lock()
_held: OrderedDict[str, Held] = OrderedDict()
_claimed: set[str] = set()  # tokens a commit is working on


def _drop_expired() -> None:
    cutoff = clock() - config.PREVIEW_TTL_SECONDS
    for token in [t for t, h in _held.items() if h.created <= cutoff]:
        del _held[token]


def _weight(h: Held) -> int:
    """What a held preview costs in memory: its file and its parsed rows, which for a long statement are the larger part."""
    return h.file_size + len(h.txns) * config.PREVIEW_ROW_BYTES


def _keep(entry: Held) -> None:
    with _lock:
        _drop_expired()
        while _held and (len(_held) >= config.PREVIEW_MAX_HELD
                         or sum(_weight(h) for h in _held.values()) + _weight(entry) > config.PREVIEW_MAX_HELD_BYTES):
            _held.popitem(last=False)
        _held[entry.token] = entry


def held(token: str, owner: str | None = None) -> Held:
    """The preview under `token`, if `owner` made it. Another session's token is refused exactly like
    an unknown one."""
    with _lock:
        _drop_expired()
        found = _held.get(token)
    if found is None or found.owner != owner:
        raise PreviewExpired("This preview has expired. Choose the file again.")
    return found


def claim(token: str, owner: str | None = None) -> Held:
    """The preview under `token`, taken for a commit: until `release` or `discard`, no other commit can take it,
    and it is refused like an unknown token. Two commits of one token at once make one import."""
    with _lock:
        _drop_expired()
        found = _held.get(token)
        if found is None or found.owner != owner or token in _claimed:
            raise PreviewExpired("This preview has expired. Choose the file again.")
        _claimed.add(token)
        return found


def release(token: str) -> None:
    """The commit did not happen: the preview can be used again."""
    with _lock:
        _claimed.discard(token)


def discard(token: str) -> None:
    """The commit happened: the token is spent."""
    with _lock:
        _claimed.discard(token)
        _held.pop(token, None)


def forget_all() -> None:
    """Every held preview. A restart forgets them too, because they live only in memory."""
    with _lock:
        _held.clear()
        _claimed.clear()


def forget_session(owner: str) -> None:
    """On that session's logout: its previews go, other sessions' stay."""
    with _lock:
        for token in [t for t, h in _held.items() if h.owner == owner]:
            del _held[token]


def forget_others(owner: str) -> None:
    """When a password change ends every other session: previews held for them can never be reached again."""
    with _lock:
        for token in [t for t, h in _held.items() if h.owner != owner]:
            del _held[token]


def sniff(data: bytes) -> str:
    """pdf, xlsx, xls or csv, from the content: the extension is never trusted."""
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        return "xlsx"
    if data[:4] == b"\xd0\xcf\x11\xe0":
        return "xls"
    head = data[:4096]
    if b"," in head[:2000] and all(b >= 32 or b in (9, 10, 13) for b in head):
        return "csv"
    raise UnsupportedFile("This is not a PDF, xlsx, xls or csv file.")


def _display_name(name: str) -> str:
    return PureWindowsPath(name).name.strip()[:255] or "statement"


def _read_file(file_type: str, data: bytes, password: str | None, progress: Callable[[int, int], None] | None,
               cancel: threading.Event | None) -> tuple[pd.DataFrame, str | None]:
    """`parsers.parse_file`, in a child process the server can stop unless `config.PARSE_ISOLATED` is off.
    A read that reports progress is a background one: it has longer, but must keep reporting."""
    args = (f"statement.{file_type}", data, password, config.MAX_PDF_PAGES)
    if not config.PARSE_ISOLATED:
        return parsers.parse_file(*args, progress)
    background = progress is not None
    return isolated.run(
        parsers.parse_file, args, timeout=config.PARSE_JOB_TIMEOUT_SECONDS if background else config.PARSE_TIMEOUT_SECONDS,
        memory=config.PARSE_MEMORY_BYTES, idle=config.PARSE_IDLE_SECONDS if background else None,
        cancel=cancel, on_progress=progress)


def _parse(file_type: str, data: bytes, password: str | None, progress: Callable[[int, int], None] | None = None,
           cancel: threading.Event | None = None) -> tuple[pd.DataFrame, str | None]:
    try:
        df, bank = _read_file(file_type, data, password, progress, cancel)
    except parsers.PasswordRequired:
        raise
    except parsers.TooManyPages as e:
        raise TooManyPages(f"This PDF has {e.pages} pages; the limit is {e.limit}.") from None
    except parsers.NoText:
        raise NoText("This PDF has no text layer. It looks like a scanned or photographed statement, and FinTrack "
                     "could not recover any transactions. Try a clearer scan or download the statement from your "
                     "bank as a PDF, Excel or CSV file.") from None
    except sheets.SheetTooLarge:
        raise TooManyRows("This file has far more rows, columns or data than a bank statement.") from None
    except parsers.StreamTooLarge:
        raise FileTooLarge("This PDF holds far more data than a bank statement.") from None
    except isolated.TimedOut:
        raise Unreadable("This file took too long to read, so it was stopped.") from None
    except isolated.OutOfMemory:
        raise Unreadable("This file needs far more memory to read than a bank statement should.") from None
    except isolated.Busy:
        raise Busy("Other statements are still being read. Wait for one to finish, then try again.") from None
    except isolated.Cancelled:
        raise Cancelled("The request was cancelled.") from None
    except isolated.Isolated as e:  # the child died or could not be confined
        log.error("reading a file in a child failed: %s", e)
        raise Unreadable("This file could not be read as a bank statement.") from e
    except sheets.EncryptedWorkbook:
        raise EncryptedSpreadsheet("This workbook is password-protected. Export it again without a password.") from None
    except Exception as e:  # any library failure on a corrupt file; the message could hold file content
        raise Unreadable("This file could not be read as a bank statement.") from e
    if not isinstance(df, pd.DataFrame):
        raise Unreadable("This file could not be read as a bank statement.")
    return df, bank


def today_iso() -> str:
    return date.today().isoformat()


def _txns(df: pd.DataFrame) -> list[NewTxn]:
    try:
        rows = parsers.paise_rows(df)
    except (ValueError, TypeError, ArithmeticError) as e:
        raise Unreadable("A row of this file has an amount that could not be read.") from e
    last = (date.fromisoformat(today_iso()) + timedelta(days=365)).isoformat()
    out: list[NewTxn] = []
    for r in rows:
        if not config.FIRST_ROW_DATE <= r["txn_date"] <= last:
            raise Unreadable(f"A row of this file has a date outside {config.FIRST_ROW_DATE[:4]} to {last[:4]}.")
        dr, cr = r["debit_paise"], r["credit_paise"]
        if dr and cr:
            raise Unreadable("A row of this file has both a debit and a credit.")
        out.append(NewTxn(r["txn_date"], "debit" if dr else "credit", dr or cr, r["balance_paise"],
                          str(r["description"])[:checks.MAX_NARRATION], r["ref_no"]))
    return out


def _balance(df: pd.DataFrame, rows: list[NewTxn]) -> Balance:
    """The continuity gate. `rows` are in file order, like `df`."""
    position = {label: n for n, label in enumerate(df.index)}
    breaks = tuple(
        RowBreak(position[i] + 1, rows[position[i]].txn_date,
                 rows[position[i]].amount_paise if rows[position[i]].direction == "debit" else 0,
                 rows[position[i]].amount_paise if rows[position[i]].direction == "credit" else 0,
                 rows[position[i]].balance_paise)
        for i in checks.balance_breaks(df))
    parsed = df.attrs.get("checks") or []
    chain = next((c for c in parsed if c["name"] == "balance chain"), None)
    footer = tuple(FooterCheck(c["name"], bool(c["ok"]), int(c["expected"]), int(c["got"]))
                   for c in parsed if c["name"] != "balance chain")
    unreadable = tuple(str(i) for i in df.attrs.get("issues") or [])
    problems = len(breaks) + sum(1 for c in footer if not c.ok) + len(unreadable)
    if chain is not None and not chain["ok"] and not breaks:
        problems += 1  # the first row does not follow the opening balance the bank printed
    if problems:
        status = "fail"
    elif bool(df["balance"].isna().all()):
        status = "not_run"
    else:
        status = "pass"
    return Balance(status, breaks, footer, unreadable, problems)


def _totals(rows: list[NewTxn], opening: object) -> Totals:
    first, last = rows[0], rows[-1]
    if isinstance(opening, int):
        start: int | None = opening
    elif first.balance_paise is None:
        start = None
    else:
        start = first.balance_paise + (first.amount_paise if first.direction == "debit" else -first.amount_paise)
    return Totals(
        sum(r.amount_paise for r in rows if r.direction == "debit"),
        sum(r.amount_paise for r in rows if r.direction == "credit"),
        sum(1 for r in rows if r.direction == "debit"), sum(1 for r in rows if r.direction == "credit"),
        start, last.balance_paise)


def _build(name: str, data: bytes, password: str | None, progress: Callable[[int, int], None] | None = None,
           owner: str | None = None, cancel: threading.Event | None = None) -> Held:
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise FileTooLarge(f"This file is larger than {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    file_type = sniff(data)
    df, bank = _parse(file_type, data, password, progress, cancel)
    if len(df) == 0:
        raise NoTransactions("No transactions were found in this file.")
    if len(df) > config.MAX_IMPORT_ROWS:
        raise TooManyRows(f"This file has {len(df)} rows; the limit is {config.MAX_IMPORT_ROWS}.")
    file_order = _txns(df)
    balance = _balance(df, file_order)
    flag_map = checks.row_flags(df)
    flags = [tuple(f for f in flag_map[i] if f in STORED_FLAGS) for i in df.index]
    # oldest first: a newest-first file is read backwards, and a day listed the other way is put right by its balances
    order = chain.chronological([t.txn_date for t in file_order],
                                [t.amount_paise if t.direction == "credit" else -t.amount_paise for t in file_order],
                                [t.balance_paise for t in file_order])
    file_order = [file_order[i] for i in order]
    flags = [flags[i] for i in order]
    if any(a.txn_date > b.txn_date for a, b in zip(file_order, file_order[1:])):
        raise Unreadable("The rows of this file are not in date order.")
    header = df.attrs.get("header")
    header = header if isinstance(header, Header) else Header()
    controls = df.attrs.get("controls") or {}
    printed = header.period_from is not None and header.period_to is not None
    return Held(
        token=secrets.token_urlsafe(16), created=clock(), owner=owner,
        layout_changed=df.attrs.get("layout_changed"), file_name=_display_name(name), file_type=file_type,
        file_size=len(data), file_hash=file_hash(data), data=data, detected_bank=bank or None,
        txns=tuple(file_order), flags=tuple(flags), file_rows=tuple(i + 1 for i in order), header=header,
        footer={k: int(v) for k, v in controls.items()}, totals=_totals(file_order, df.attrs.get("opening_paise")),
        balance=balance,
        period_from=header.period_from if printed and header.period_from else file_order[0].txn_date,
        period_to=header.period_to if printed and header.period_to else file_order[-1].txn_date)


def known_banks() -> tuple[str, ...]:
    names = {p.name for p in sheets.load_profiles()} | {n for _, n in parsers.BANKS}
    return tuple(sorted(names))


def _canonical_bank(text: str) -> str:
    for name in known_banks():
        if name.casefold() == " ".join(text.split()).casefold():
            return name
    raise UnknownBank(f"'{text.strip()}' is not a bank FinTrack knows.")


def _last4(masked: str | None) -> str | None:
    digits = re.sub(r"\D", "", masked or "")
    return digits[-4:] if len(digits) >= 4 else None


def same_number(a: str | None, b: str | None) -> bool:
    """Two masked account numbers are the same account when both show the same last four digits. Masks
    differ in length between a bank's spreadsheet and PDF, so only the digits can be compared."""
    last = _last4(a)
    return last is not None and last == _last4(b)


def different_number(a: str | None, b: str | None) -> bool:
    """Both show at least four digits and they differ: not the same account."""
    la, lb = _last4(a), _last4(b)
    return la is not None and lb is not None and la != lb


def propose(kind: str, bank: str, masked: str | None, parent: int | None = None, label: str = "") -> NewAccount:
    last = _last4(masked)
    name = " ".join(filter(None, [bank, label or kind, f"ending {last}" if last else None]))
    return NewAccount(kind, name, bank, masked, parent)


def _choice(conn: Connection, held_: Held, bank: str | None) -> tuple[AccountChoice, int | None, int | None]:
    """The account decision, with the new and duplicate row counts when it is settled."""
    n = len(held_.txns)
    if bank is None:
        return AccountChoice("needs_bank", None, (), None), None, None
    pool = [a for a in accounts.list_accounts(conn)
            if a.kind in STATEMENT_KINDS and (a.bank or "").casefold() == bank.casefold()]
    masked = held_.header.account_no_masked
    proposal = propose("savings", bank, masked)
    if masked is not None:
        same = [a for a in pool if same_number(a.account_no_masked, masked)]
        if len(same) == 1:
            dup = transactions.count_existing(conn, same[0].id, held_.txns)
            return AccountChoice("matched", same[0].id, (), None), n - dup, dup
        # no match by number: only accounts with no number could still be this one
        offered = same or [a for a in pool if _last4(a.account_no_masked) is None]
    else:
        offered = pool  # a spreadsheet may print no number: the user picks, nothing is guessed
    if not offered:
        return AccountChoice("proposed", None, (), proposal), n, 0
    return AccountChoice("choose", None, _candidates(conn, held_, offered), proposal), None, None


def _candidates(conn: Connection, held_: Held, offered: list[Account]) -> tuple[Candidate, ...]:
    return tuple(Candidate(a.id, a.name, a.account_no_masked, transactions.count_existing(conn, a.id, held_.txns))
                 for a in offered)


def _deposit(conn: Connection, held_: Held, bank: str | None, choice: AccountChoice) -> DepositChoice | None:
    h = held_.header
    if bank is None or h.mod_balance_paise is None or h.mod_balance_date is None:
        return None
    if choice.account_id is not None:
        found = [a for a in accounts.list_accounts(conn) if a.kind == "deposit" and a.parent_account_id == choice.account_id]
        if len(found) == 1:
            return DepositChoice(found[0].id, None, h.mod_balance_paise, h.mod_balance_date)
        if len(found) > 1:
            return DepositChoice(None, None, h.mod_balance_paise, h.mod_balance_date, ambiguous=True)
    return DepositChoice(None, propose("deposit", bank, None, choice.account_id, "MOD deposit"),
                         h.mod_balance_paise, h.mod_balance_date)


def resolve_bank(held_: Held, override: str | None) -> tuple[str | None, str, int | None]:
    """The bank to use, whether it was `detected` or chosen by the `user`, and the detection confidence."""
    bank = _canonical_bank(override) if override and override.strip() else held_.detected_bank
    source = "detected" if bank == held_.detected_bank else "user"
    confidence = None
    if source == "detected" and bank is not None:
        confidence = PROFILE_CONFIDENCE if bank in {p.name for p in sheets.load_profiles()} else KEYWORD_CONFIDENCE
    return bank, source, confidence


def _view(conn: Connection, held_: Held, override: str | None) -> Preview:
    bank, source, confidence = resolve_bank(held_, override)
    choice, new, dup = _choice(conn, held_, bank)
    again = transactions.active_imports_with_hash(conn, held_.file_hash)
    h = held_.header
    return Preview(
        token=held_.token, file_name=held_.file_name, file_type=held_.file_type, file_size=held_.file_size,
        file_hash=held_.file_hash, bank=bank, bank_source=source, bank_confidence=confidence,
        known_banks=known_banks(), holder_name=h.holder_name, account_no_masked=h.account_no_masked,
        period_from=held_.period_from, period_to=held_.period_to, rows=len(held_.txns), totals=held_.totals,
        footer=held_.footer, balance=held_.balance, account=choice, deposit=_deposit(conn, held_, bank, choice),
        rows_new=new, rows_duplicate=dup, already_imported=again[0] if again else None,
        layout_changed=held_.layout_changed)


def check_bank(bank: str | None) -> None:
    """Refuse a bank FinTrack does not know, before the (slow) parse."""
    if bank and bank.strip():
        _canonical_bank(bank)


def preview_file(conn: Connection, name: str, data: bytes, password: str | None, bank: str | None,
                 owner: str | None = None, cancel: threading.Event | None = None) -> Preview:
    """Parse and check one file and hold the result for `owner`. Nothing is written to the database or to disk.
    `cancel`, set from another thread, stops the read."""
    check_bank(bank)
    held_ = _build(name, data, password, owner=owner, cancel=cancel)
    _keep(held_)
    return _view(conn, held_, bank)


def hold_file(name: str, data: bytes, password: str | None, progress: Callable[[int, int], None] | None = None,
              owner: str | None = None) -> str:
    """The parse and checks of `preview_file` without the database part, for a background job: the held
    preview's token, to be read with `get_preview`. `progress(done, total)` is called as pages are read."""
    held_ = _build(name, data, password, progress, owner)
    _keep(held_)
    return held_.token


def get_preview(conn: Connection, token: str, bank: str | None, owner: str | None = None) -> Preview:
    """The held preview again, recomputed against the accounts as they are now and an optional bank override."""
    return _view(conn, held(token, owner), bank)


@dataclass(frozen=True)
class PreviewRow:
    file_row: int  # 1-based position in the uploaded file; matches RowBreak.row
    txn_date: str
    direction: str
    amount_paise: int
    balance_paise: int | None
    narration: str
    ref_no: str | None
    flags: tuple[str, ...]


@dataclass(frozen=True)
class RowsPage:
    total: int  # rows that match the filter
    rows: tuple[PreviewRow, ...]  # oldest first, from `offset`


def preview_rows(token: str, offset: int, limit: int, flagged_only: bool, owner: str | None = None) -> RowsPage:
    """A page of the parsed rows, oldest first, optionally only those with a flag. Reads only the held
    result, so it costs no parse."""
    entry = held(token, owner)
    rows = [PreviewRow(entry.file_rows[i], t.txn_date, t.direction, t.amount_paise,
                       t.balance_paise, t.narration, t.ref_no, entry.flags[i])
            for i, t in enumerate(entry.txns) if entry.flags[i] or not flagged_only]
    return RowsPage(len(rows), tuple(rows[offset:offset + limit]))
