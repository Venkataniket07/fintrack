"""PDF statements read by column position, never by scanning a line for numbers.

pdfplumber hands over every word with its x position. A transaction line starts with a date and ends
with amount cells; between them sit the description and, on some banks, a reference and a value date.
Column x positions are learned from the amount cells themselves (right-aligned, left-aligned or
centred: whichever alignment gives the tightest columns), so a PDF with no header text still reads.
The rightmost column is the balance, then credit, then debit. An amount that sits inside a narration
is part of a text cell, so it can never become a column.
"""
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import NamedTuple
from statistics import fmean, median

from . import sheets
from .header import Header, read_header
from .money import MoneyError, to_paise
from .parsers import CREDIT_HINT, DATE_PAT, detect_bank, parse_date

LINE_TOL = 2.5        # words whose tops differ by less than this are on one line
CLUSTER_GAP = 12.0    # amount cells closer than this share a column
PRE_RATIO = 0.8       # a line this much closer to a row than the line pitch belongs to the row below it
EDGE = 2.0           # slack when testing whether a wrapped line sits inside the description column
PIECE_GAP = 15.0     # words further apart than this are separate pieces (a label and its value, or two columns)
WRAP_REACH = 16.0    # a wrapped header value continues within this many points below its first line
STACK_REACH = 24.0   # a value printed under its label sits within this many points below it
WRAP_X = 3.0         # ... lined up with the value within this many points
WRAP_TEXT = re.compile(r"[A-Za-z][A-Za-z .'-]*")  # and is plain words, like the rest of a name
AMOUNT = re.compile(r"-?\d[\d,]*\.\d+(?:\((?:dr|cr)\))?", re.I)  # a (Dr)/(Cr) suffix may be stuck to it
YEAR = re.compile(r"\d{4}")  # the year of a date that wrapped after its last dash
SERIAL = re.compile(r"\d{1,5}")  # a serial number column before the date
SIDE = re.compile(r"\((dr|cr)\)$", re.I)
FILLER = {"inr", "rs", "rs.", "₹", "cr", "dr", "cr.", "dr."}
SUMMARY = re.compile(r"statement summary|transaction total", re.I)
OPENING = re.compile(r"opening bal\D{0,40}?(-?(?:\d[\d,]*)?\.\d{2})", re.I)  # Axis prints a zero as ".00"
BRANCH = re.compile(r"\d{1,6}")  # a branch code after the balance
FOOTER_AMOUNT = re.compile(r"-?(?:\d[\d,]*)?\.\d{2}")
TOTAL_LINE = re.compile(r"transaction total\b", re.I)
CLOSING_LINE = re.compile(r"closing balance\b", re.I)
ANCHORS = ("x1", "x0", "mid")


@dataclass
class Word:
    text: str
    x0: float
    x1: float
    top: float
    size: float


@dataclass
class Line:
    page: int
    top: float
    words: list[Word]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass
class Cell:
    words: list[Word]
    kind: str  # "date", "amount" or "text"
    seg: int   # cells of one segment sit closer than a word space: a narration holding a date is one segment

    @property
    def x0(self) -> float:
        return self.words[0].x0

    @property
    def x1(self) -> float:
        return self.words[-1].x1

    def anchor(self, name: str) -> float:
        return {"x0": self.x0, "x1": self.x1, "mid": (self.x0 + self.x1) / 2}[name]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass
class Candidate:
    """A line that starts with a date and ends with amount cells: one transaction."""
    line: Line
    iso: str
    lead: list[Cell]     # between the date and the amounts: value date, description, reference
    amounts: list[Cell]


@dataclass
class Row:
    cand: Candidate
    debit: int
    credit: int
    balance: int
    chunks: list[str]
    ref: str | None
    amount: int = 0      # set when the side must come from the balance movement
    lead_text: str = ""  # a first line printed above the date line


def lines_of(page: int, words: list[Word]) -> list[Line]:
    out: list[Line] = []
    for w in sorted(words, key=lambda w: (w.top, w.x0)):
        if out and abs(w.top - out[-1].top) <= LINE_TOL:
            out[-1].words.append(w)
        else:
            out.append(Line(page, w.top, [w]))
    for ln in out:
        ln.words.sort(key=lambda w: w.x0)
    return out


def join_split_dates(lines: list[Line]) -> list[Line]:
    """Union Bank prints some dates over two lines: `dd-mm-` and the start of the narration, then the line of
    figures, then the `yyyy` and the narration's end. The three become one line that starts with the whole date,
    so the row is read like any other; a line that does not fit that shape is left alone."""
    out: list[Line] = []
    i = 0
    while i < len(lines):
        merged = _join_three(lines[i:i + 3])
        if merged is not None:
            out.append(merged)
            i += 3
        else:
            out.append(lines[i])
            i += 1
    return out


def _join_three(trio: list[Line]) -> Line | None:
    if len(trio) < 3 or len({ln.page for ln in trio}) != 1:
        return None
    first, figures, last = trio
    day, year = first.words[0], last.words[0]
    if not (day.text.endswith("-") and YEAR.fullmatch(year.text) and abs(day.x0 - year.x0) <= WRAP_X):
        return None
    if split_date(figures.words) is not None or not _is_date(day.text + year.text):
        return None
    narration = first.words[1:] + last.words[1:]
    start = narration[0].x0 if narration else math.inf
    date = Word(day.text + year.text, day.x0, max(day.x1, year.x1), figures.top, day.size)
    words = [date] + [w for w in figures.words if w.x0 < start] + narration + [w for w in figures.words if w.x0 >= start]
    merged = Line(figures.page, figures.top, words)
    return merged if candidate(merged) is not None else None


def _is_date(text: str) -> bool:
    return re.fullmatch(DATE_PAT, text) is not None and parse_date(text) is not None


def split_date(words: list[Word]) -> tuple[str, int] | None:
    """ISO date and the number of words it used: `01/04/26` is one word, `01 Apr 2026` is three."""
    for n in (1, 3):
        text = " ".join(w.text for w in words[:n])
        if len(words) >= n and _is_date(text):
            iso = parse_date(text)
            if iso:
                return iso, n
    return None


def _cell_kind(words: list[Word]) -> str:
    text = " ".join(w.text for w in words)
    if _is_date(text):
        return "date"
    toks = [w.text for w in words]
    numeric = [t for t in toks if AMOUNT.fullmatch(t) or t == "-"]
    if numeric and all(t in numeric or t.lower() in FILLER for t in toks):
        return "amount"
    return "text"


def _numeric(text: str) -> bool:
    return AMOUNT.fullmatch(text) is not None or text == "-"


def make_cells(words: list[Word]) -> list[Cell]:
    """Words joined into segments at horizontal gaps wider than the font size, and a segment into
    cells: a date stands alone, and so does each amount (a credit and the balance can sit closer
    than a word space)."""
    groups: list[tuple[int, list[Word]]] = []
    seg = 0
    for w in words:
        prev = groups[-1][1][-1] if groups else None
        if prev is not None and w.x0 - prev.x1 > max(prev.size, 6.0):
            seg += 1
        joins = (prev is not None and groups[-1][0] == seg
                 and _is_date(w.text) == _is_date(prev.text) and not (_numeric(w.text) and _numeric(prev.text)))
        if joins:
            groups[-1][1].append(w)
        else:
            groups.append((seg, [w]))
    return [Cell(g, _cell_kind(g), s) for s, g in groups]


def _lead(line: Line) -> tuple[tuple[str, int], int] | None:
    """The date a line starts with, as `split_date` gives it, and the number of words (a serial number) before it."""
    lead = split_date(line.words)
    if lead is not None:
        return lead, 0
    if len(line.words) > 1 and SERIAL.fullmatch(line.words[0].text):
        lead = split_date(line.words[1:])
        return (lead, 1) if lead is not None else None
    return None


def candidate(line: Line, branch: bool = False) -> Candidate | None:
    """`branch`: a short number after the last amount is a branch code, not part of the line's figures."""
    found = _lead(line)
    if found is None:
        return None
    (iso, n), skip = found
    words = line.words[skip + n:]
    if branch and len(words) > 1 and BRANCH.fullmatch(words[-1].text) and AMOUNT.fullmatch(words[-2].text):
        words = words[:-1]  # printed within a word space of the balance, it would be joined to it as text
    cells = make_cells(words)
    if branch and len(cells) > 1 and cells[-1].kind == "text" and BRANCH.fullmatch(cells[-1].text):
        cells = cells[:-1]
    text_segs = {c.seg for c in cells if c.kind == "text"}  # an amount typed inside a narration is not a column
    k = len(cells)
    while k > 0 and cells[k - 1].kind == "amount" and cells[k - 1].seg not in text_segs:
        k -= 1
    if k == len(cells):
        return None
    return Candidate(line, iso, cells[:k], cells[k:])


def _split_lead(cand: Candidate, ref_first: bool = False) -> tuple[list[Cell], list[Cell]]:
    """The description (the first segment with text, so a date inside a narration stays in it) and the
    reference cells after it; a value date is skipped. With `ref_first` the first text segment is the
    reference and the description is the one after it."""
    segs = sorted({c.seg for c in cand.lead if c.kind == "text"})
    if not segs:
        return [], []
    pick = segs[1] if ref_first and len(segs) > 1 else segs[0]
    desc = [c for c in cand.lead if c.seg == pick]
    while desc[0].kind == "date":  # a value date printed within a word space of the description is not part of it
        desc = desc[1:]
    return desc, [c for c in cand.lead if c.seg != pick and c.kind == "text"]


def _clusters(values: list[float]) -> list[list[float]]:
    out: list[list[float]] = []
    for v in sorted(values):
        if out and v - out[-1][-1] <= CLUSTER_GAP:
            out[-1].append(v)
        else:
            out.append([v])
    return out


def amount_columns(cells: list[Cell]) -> tuple[str, list[float]]:
    """Alignment and centres of the amount columns, left to right: the alignment with the fewest,
    tightest clusters wins (right-aligned amounts share an x1, left-aligned an x0, centred a middle)."""
    best: tuple[tuple[int, float], str, list[list[float]]] | None = None
    for name in ANCHORS:
        cl = _clusters([c.anchor(name) for c in cells])
        key = (len(cl), sum(c[-1] - c[0] for c in cl))
        if best is None or key < best[0]:
            best = (key, name, cl)
    assert best is not None
    return best[1], [fmean(c) for c in best[2]]


def _column(cell: Cell, anchor: str, centres: list[float]) -> int:
    a = cell.anchor(anchor)
    return min(range(len(centres)), key=lambda i: abs(centres[i] - a))


def _paise(cell: Cell) -> int | None:
    """None for a dash (an empty cell); MoneyError when the text is not an exact amount."""
    return to_paise(" ".join(w.text for w in cell.words))


def _opening(lines: list[Line]) -> int | None:
    for i, ln in enumerate(lines):
        if not re.search(r"opening bal", ln.text, re.I):
            continue
        m = OPENING.search(ln.text)
        text = m.group(1) if m else None
        if text is None and i + 1 < len(lines) and AMOUNT.fullmatch(lines[i + 1].words[0].text):
            text = lines[i + 1].words[0].text  # a label row, then a row of figures
        if text is not None:
            try:
                return to_paise(text)
            except MoneyError:
                return None
    return None


def _footer(lines: list[Line], anchor: str, centres: list[float], debit_col: int | None, credit_col: int | None) -> dict[str, int]:
    """The figures of a TRANSACTION TOTAL line (debits and credits, by the column each sits in; an empty side is
    printed as ".00") and of a CLOSING BALANCE line."""
    out: dict[str, int] = {}
    for ln in lines:
        total, closing = TOTAL_LINE.match(ln.text), CLOSING_LINE.match(ln.text)
        if not (total or closing):
            continue
        for w in (w for w in ln.words if FOOTER_AMOUNT.fullmatch(w.text)):
            try:
                paise = to_paise(w.text)
            except MoneyError:
                continue
            if paise is None:
                continue
            col = _column(Cell([w], "amount", 0), anchor, centres)
            if closing:
                out.setdefault("closing", paise)
            elif col == debit_col:
                out.setdefault("debits", paise)
            elif col == credit_col:
                out.setdefault("credits", paise)
    return out


def _mask(text: str) -> str:
    return re.sub(r"\d", "9", text.lower())


def _branch_codes(lines: list[Line]) -> bool:
    """Whether the bank's profile says a branch code follows the balance. The bank is named above the first
    line that starts with a date, which is before the transaction lines can be told from their branch codes."""
    head = []
    for ln in lines:
        if _lead(ln) is not None:
            break
        head.append(ln.text)
    profile = sheets.detect_profile(" ".join(head))
    return bool(profile and profile.pdf_branch)


def read_statement(pages: list[list[Word]]) -> sheets.Statement | None:
    """Rows, bank and checks of a PDF statement, or None when no transaction lines are found."""
    all_lines = join_split_dates([ln for n, words in enumerate(pages) for ln in lines_of(n, words)])
    branch = _branch_codes(all_lines)
    cands = {id(ln): c for ln in all_lines if (c := candidate(ln, branch)) is not None}
    if not cands:
        return None
    ordered = [cands[id(ln)] for ln in all_lines if id(ln) in cands]
    anchor, centres = amount_columns([a for c in ordered for a in c.amounts])
    if len(centres) < 2:
        return None
    by_position = len(centres) >= 3
    bal_col, credit_col, debit_col = len(centres) - 1, len(centres) - 2, len(centres) - 3
    # the bank comes from the text above the first transaction, never from a narration
    header_lines = _before(all_lines, cands)
    header = " ".join(ln.text for ln in header_lines)
    profile = sheets.detect_profile(header)
    ref_first = bool(profile and profile.pdf_ref_first)
    centred = bool(profile and profile.pdf_centred)

    issues: list[str] = []
    rows: list[Row] = []
    for c in ordered:
        cols = [_column(a, anchor, centres) for a in c.amounts]
        if cols[-1] != bal_col:
            issues.append(f"page {c.line.page + 1}: no balance on the line of {c.iso}")
            continue
        try:
            vals = {col: _paise(a) for col, a in zip(cols, c.amounts)}
        except MoneyError as e:
            issues.append(f"page {c.line.page + 1}: {e}")
            continue
        bal = vals[bal_col]
        debit = vals.get(debit_col) if by_position else None
        credit = vals.get(credit_col) if by_position else None
        tag = SIDE.search(c.amounts[-2].text) if len(c.amounts) > 1 else None
        side = vals[cols[-2]] if tag else vals.get(bal_col - 1)
        if tag and side is not None:  # the suffix names the side, even when the sides print at different x positions
            debit, credit = (abs(side), None) if tag.group(1).lower() == "dr" else (None, abs(side))
            side = None
        if bal is None or any(v is not None and v < 0 for v in (debit, credit, side)):
            issues.append(f"page {c.line.page + 1}: unreadable amounts on the line of {c.iso}")
            continue
        desc, refs = _split_lead(c, ref_first)
        if not (debit or credit or side):
            if not re.search(r"(?:opening|closing) bal", " ".join(d.text for d in desc), re.I):  # a balance line, not a transaction
                issues.append(f"page {c.line.page + 1}: no amount on the line of {c.iso}")
            continue
        rows.append(Row(c, debit or 0, credit or 0, bal, [" ".join(d.text for d in desc)] if desc else [],
                        " ".join(r.text for r in refs) or None, 0 if by_position else side or 0))

    # wrapped narration lines: only words inside the description column, never header or footer notes
    left = min((d[0].x0 for r in rows if (d := _split_lead(r.cand, ref_first)[0])), default=0.0) - 6
    right = min((cell.x0 for r in rows for cell in _after_desc(r.cand, ref_first)), default=math.inf)
    for r in rows:  # a reference printed close to a long narration shares its segment: split it off by position
        words = [w for d in _split_lead(r.cand, ref_first)[0] for w in d.words]
        late = [w.text for w in words if w.x0 >= right - EDGE]
        if late:
            r.chunks = [" ".join(w.text for w in words if w.x0 < right - EDGE)]
            r.ref = " ".join(filter(None, [" ".join(late), r.ref]))
    by_line = {id(r.cand.line): r for r in rows}
    skip = {id(c.line) for c in ordered} - set(by_line)
    zone = _repeated(all_lines, ordered, len(pages))

    def in_column(ln: Line) -> bool:
        return id(ln) not in zone and all(w.x0 >= left and w.x1 <= right + EDGE for w in ln.words)

    # a line closer to a row than the usual line pitch is that row's own first line (SBI prints the
    # transaction label above the date line); everything else below a row continues that row
    gaps = [b.top - a.top for a, b in zip(all_lines, all_lines[1:])
            if id(a) in by_line and id(b) not in cands and b.page == a.page and in_column(b)]
    pitch = median(gaps) if gaps else math.inf
    pre = {id(b): a for a, b in zip(all_lines, all_lines[1:])
           if id(b) in by_line and id(a) not in cands and a.page == b.page and in_column(a)
           and b.top - a.top < PRE_RATIO * pitch}
    claimed = {id(a) for a in pre.values()}
    for ln_id, a in pre.items():
        by_line[ln_id].lead_text = a.text
    current: Row | None = None
    for ln in [] if centred else all_lines:
        if SUMMARY.search(ln.text):
            break
        if id(ln) in by_line:
            current = by_line[id(ln)]
        elif id(ln) in skip:
            current = None
        elif current is not None and id(ln) not in claimed and in_column(ln):
            current.chunks.append(ln.text)
    if centred:
        _attach_nearest(all_lines, rows, by_line, in_column)

    bank = profile.name if profile else detect_bank(header)
    sep = "" if profile and profile.pdf_wrap == "none" else " "
    refs = profile.refs if profile else []
    opening = _opening(all_lines)
    out: list[dict] = []
    for n, r in enumerate(rows, 1):
        desc = " ".join(f"{r.lead_text} {sep.join(r.chunks)}".split()) or "UNKNOWN"
        out.append({"txn_date": r.cand.iso, "description": desc, "ref_no": sheets.pick_ref(r.ref, desc, refs),
                    "debit_paise": r.debit, "credit_paise": r.credit, "balance_paise": r.balance,
                    "sheet_row": n, "amount": r.amount})
    if not by_position:
        _sides_from_balance(out, opening, issues)
    controls = {"opening": opening} if opening is not None else {}
    if profile and profile.footer_rows:
        controls.update(_footer(all_lines, anchor, centres, debit_col if by_position else None, credit_col if by_position else None))
    checks, first_opening = sheets.reconcile(out, controls)
    parsed = read_header(_header_rows(header_lines, profile.pdf_header_stacked), profile.header) if profile else Header()
    return sheets.Statement(bank or "", out, controls, checks, issues,
                            opening if opening is not None else first_opening, parsed)


def _attach_nearest(all_lines: list[Line], rows: list[Row], by_line: dict[int, Row],
                    in_column: Callable[[Line], bool]) -> None:
    """The description is centred on the line of figures, so its lines sit above and below that line:
    each line in the description column goes to the nearest row on its page, within one row pitch."""
    per_page: dict[int, list[Row]] = {}
    for r in rows:
        per_page.setdefault(r.cand.line.page, []).append(r)
    steps = [b.cand.line.top - a.cand.line.top for rs in per_page.values() for a, b in zip(rs, rs[1:])]
    reach = median(steps) if steps else math.inf
    above: dict[int, list[str]] = {id(r): [] for r in rows}
    below: dict[int, list[str]] = {id(r): [] for r in rows}
    for ln in all_lines:
        if SUMMARY.search(ln.text):
            break
        if id(ln) in by_line or ln.page not in per_page or not in_column(ln):
            continue
        near = min(per_page[ln.page], key=lambda r: abs(r.cand.line.top - ln.top))
        if abs(near.cand.line.top - ln.top) < reach:
            (above if ln.top < near.cand.line.top else below)[id(near)].append(ln.text)
    for r in rows:
        r.chunks = above[id(r)] + r.chunks + below[id(r)]


class Piece(NamedTuple):
    text: str
    x0: float
    x1: float


def _pieces(line: Line) -> list[Piece]:
    """The line's words grouped into runs. A wide gap starts a new piece, like a new spreadsheet cell."""
    out: list[list[Word]] = [[line.words[0]]]
    for prev, w in zip(line.words, line.words[1:]):
        if w.x0 - prev.x1 > PIECE_GAP:
            out.append([])
        out[-1].append(w)
    return [Piece(" ".join(w.text for w in p), p[0].x0, p[-1].x1) for p in out]


def _header_rows(lines: list[Line], stacked: bool = False) -> list[list[str]]:
    """Header lines as rows of pieces. A value that wraps (a long holder name) continues on a later line
    as one lone piece lined up with the value, left or right edge (values may be right-aligned); it is
    joined to that value, wherever the other column's text falls between."""
    rows = [_pieces(ln) for ln in lines]
    joined: set[int] = set()
    for i, row in enumerate(rows):
        if len(row) < 2:
            continue
        for j in range(i + 1, len(lines)):
            if lines[j].top - lines[i].top > WRAP_REACH:
                break
            if len(rows[j]) != 1 or j in joined:
                continue
            nxt = rows[j][0]
            aligned = abs(nxt.x0 - row[1].x0) <= WRAP_X or abs(nxt.x1 - row[1].x1) <= WRAP_X
            if aligned and WRAP_TEXT.fullmatch(nxt.text):
                row[1] = Piece(f"{row[1].text} {nxt.text}", row[1].x0, max(row[1].x1, nxt.x1))
                joined.add(j)
                break
    out = [[piece.text for piece in row] for i, row in enumerate(rows) if i not in joined]
    return out + _stacked(lines, rows, joined) if stacked else out


def _stacked(lines: list[Line], rows: list[list[Piece]], joined: set[int]) -> list[list[str]]:
    """A label with its value on the line below it, in the same columns (Bank of Baroda). Each label
    piece (no digits) is paired with the first piece below it that overlaps it; the pair comes last, so
    it only fills what the usual layouts leave empty."""
    out: list[list[str]] = []
    for i, row in enumerate(rows):
        if i in joined:
            continue
        for label in (p for p in row if not re.search(r"\d", p.text)):
            for j in range(i + 1, len(lines)):
                if lines[j].top - lines[i].top > STACK_REACH:
                    break
                value = next((q for q in rows[j] if q.x0 < label.x1 and q.x1 > label.x0
                              and re.search(r"[A-Za-z0-9]", q.text)), None)
                if j not in joined and value is not None:
                    out.append([f"{label.text} {value.text}"])
                    break
    return out


def _before(lines: list[Line], cands: dict[int, Candidate]) -> list[Line]:
    out: list[Line] = []
    for ln in lines:
        if id(ln) in cands:
            break
        out.append(ln)
    return out


def _after_desc(cand: Candidate, ref_first: bool = False) -> list[Cell]:
    """Cells to the right of the description: reference, value date and the amounts."""
    desc, _ = _split_lead(cand, ref_first)
    right = [c for c in cand.lead if desc and c.seg > desc[0].seg]
    return right + cand.amounts


def _repeated(lines: list[Line], cands: list[Candidate], n_pages: int) -> set[int]:
    """Page furniture: lines above the first row of a page whose text (digits masked) is on at least
    half the pages. Lines below a row can be a real continuation, and a payee repeats legitimately."""
    if n_pages < 2:
        return set()
    first_row: dict[int, float] = {}
    for c in cands:
        first_row.setdefault(c.line.page, c.line.top)
    # a line hugging the first row is that row's own label, not furniture
    top = [ln for ln in lines if ln.top + 1.2 * ln.words[0].size < first_row.get(ln.page, math.inf)]
    pages: dict[str, set[int]] = {}
    for ln in top:
        pages.setdefault(_mask(ln.text), set()).add(ln.page)
    need = max(2, math.ceil(n_pages / 2))
    return {id(ln) for ln in top if len(pages[_mask(ln.text)]) >= need}


def _sides_from_balance(rows: list[dict], opening: int | None, issues: list[str]) -> None:
    """One column holds the amounts of both sides: the balance movement says which side each is.
    The first row needs the opening balance printed on the statement; without it the narration guesses."""
    if not rows:
        return
    desc = rows[0]["txn_date"] > rows[-1]["txn_date"]
    prev = opening
    for r in (reversed(rows) if desc else rows):
        amount = r.pop("amount")
        if r["debit_paise"] or r["credit_paise"]:  # the line named its own side
            prev = r["balance_paise"]
            continue
        if prev is None:
            credit = bool(CREDIT_HINT.search(r["description"]))
            issues.append(f"row {r['sheet_row']}: side guessed from the narration, no opening balance on the statement")
        else:
            credit = r["balance_paise"] > prev
        r["credit_paise" if credit else "debit_paise"] = amount
        prev = r["balance_paise"]
