"""Bank-profile spreadsheet importer (xlsx, xls, csv).

A profile in backend/banks/*.yaml names the columns, date formats and description wrapping for one
bank. This module finds the header row, reads the rows, pulls the control totals the bank prints in
the footer and reconciles them with the parsed rows. File type comes from the content, never the
extension. Returns None when no profile matches, so the caller can fall back to generic detection.
"""
import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

from . import chain, config
from .header import Header, HeaderSpec, parse_spec, read_header
from .money import MoneyError, to_paise

BANKS_DIR = Path(__file__).resolve().parents[1] / "banks"
REQUIRED = ("date", "description", "debit", "credit", "balance")
LABELS = {
    "opening": re.compile(r"opening bal|brought forward", re.I),
    "debits": re.compile(r"^(total )?debits", re.I),
    "credits": re.compile(r"^(total )?credits", re.I),
    "closing": re.compile(r"closing bal", re.I),
    "dr_count": re.compile(r"dr count", re.I),
    "cr_count": re.compile(r"cr count", re.I),
}
COUNTS = ("dr_count", "cr_count")
TOTAL_ROW = re.compile(r"transaction total$", re.I)  # Axis: a row of the table under the data
CLOSING_ROW = re.compile(r"closing balance$", re.I)
DASHES = re.compile(r"^[*\-=_\s]{4,}$")
FOOTER_TEXT = re.compile(r"computer generated|end of statement|generated on|statement summary|does not require", re.I)


class NotASpreadsheet(ValueError):
    pass


class SheetTooLarge(ValueError):
    """More rows, columns or unzipped bytes than any statement has. Not a `NotASpreadsheet`: the file is not
    handed on to the generic reader, which would meet the same size."""


class EncryptedWorkbook(ValueError):
    """Password-protected xlsx. Decrypting needs a dependency we do not have; export it unlocked."""


@dataclass
class Profile:
    name: str
    detect: list
    columns: dict
    dates: list
    wrap: str = "space"
    refs: list = field(default_factory=list)
    pdf_wrap: str = "space"  # joining a PDF narration wrapped over lines: space, or none (cut mid-word)
    pdf_ref_first: bool = False  # the PDF prints the reference column before the description
    pdf_header_stacked: bool = False  # in the PDF header block a value is printed under its label
    pdf_centred: bool = False  # the PDF centres the description on the line of figures: lines above and below it
    header: HeaderSpec = field(default_factory=HeaderSpec)  # where to find holder, account number, period
    pdf_branch: bool = False  # the PDF prints a branch code after the balance, which is not an amount
    footer_rows: bool = False  # the statement ends with TRANSACTION TOTAL and CLOSING BALANCE rows to check the rows against


@dataclass
class Statement:
    bank: str
    rows: list           # dicts, file order
    controls: dict       # figures the bank printed in the footer (paise, counts)
    checks: list         # {"name", "ok", "expected", "got"}
    issues: list         # rows that could not be read, as text
    opening: int | None  # derived from the first chronological row
    header: Header = field(default_factory=Header)  # holder, masked account number, period (app/header.py)

    @property
    def ok(self):
        return not self.issues and all(c["ok"] for c in self.checks)

    def frame(self):
        from .parsers import COLS

        df = pd.DataFrame(self.rows)
        if df.empty:
            return pd.DataFrame(columns=COLS)
        df["debit"] = df.debit_paise / 100
        df["credit"] = df.credit_paise / 100
        df["balance"] = df.balance_paise.astype("Float64").astype(float) / 100
        df["balance_paise"] = df.balance_paise.astype("Int64")
        df["ref_no"] = df["ref_no"].astype(object).where(df["ref_no"].notna(), None)  # None, not NaN
        df = df[COLS + ["debit_paise", "credit_paise", "balance_paise"]]
        df.attrs.update(checks=self.checks, issues=self.issues, controls=self.controls, opening_paise=self.opening,
                        header=self.header)
        return df


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


@lru_cache(maxsize=1)
def load_profiles():
    out = []
    for p in sorted(BANKS_DIR.glob("*.yaml")):
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
        missing = [k for k in REQUIRED if k not in raw.get("columns", {})]
        if missing:
            raise ValueError(f"{p.name}: columns missing {missing}")
        out.append(Profile(raw["name"], raw["detect"], raw["columns"], raw["dates"], raw.get("wrap", "space"), raw.get("refs", []), raw.get("pdf_wrap", "space"),
                           raw.get("pdf_ref", "last") == "first", raw.get("pdf_header", "beside") == "stacked", raw.get("pdf_rows", "below") == "centred", parse_spec(raw.get("header"), p.name),
                           pdf_branch=bool(raw.get("pdf_branch")), footer_rows=bool(raw.get("footer_rows"))))
    return out


def _cell(v):
    if isinstance(v, str):
        v = v.strip("\r\x00") if v.strip() else None
    return v


def _check_size(rows, columns):
    if rows > config.MAX_GRID_ROWS or columns > config.MAX_GRID_COLUMNS or rows * columns > config.MAX_GRID_CELLS:
        raise SheetTooLarge(f"a sheet of {rows} rows by {columns} columns is far larger than a statement")


def check_zip(data):
    """Refuse a workbook whose parts inflate past `config.MAX_INFLATED_BYTES`, by the sizes the zip declares
    (the reader stops at them too), before any part is opened."""
    import zipfile

    try:
        parts = zipfile.ZipFile(io.BytesIO(data)).infolist()
    except zipfile.BadZipFile:
        return  # the reader reports it in its own words
    if sum(p.file_size for p in parts) > config.MAX_INFLATED_BYTES:
        raise SheetTooLarge("the workbook inflates to far more than a statement holds")


def csv_rows(text):
    """The rows of a CSV, refusing more rows or columns than `config` allows as it reads them."""
    rows = []
    for row in csv.reader(io.StringIO(text)):
        _check_size(len(rows) + 1, len(row))
        rows.append(row)
    return rows


def read_grids(data):
    """One list of rows per sheet. Empty cells are None, dates are datetimes."""
    if data[:4] == b"PK\x03\x04":
        import openpyxl

        check_zip(data)
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
        for ws in wb.worksheets:
            _check_size(ws.max_row or 0, ws.max_column or 0)  # before iter_rows pads every cell up to the last one
        return [[[_cell(c) for c in r] for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets]
    if data[:4] == b"\xd0\xcf\x11\xe0":
        import xlrd
        from xlrd.biffh import XLRDError
        from xlrd.compdoc import CompDocError

        try:
            wb = xlrd.open_workbook(file_contents=data)
        except (XLRDError, CompDocError) as e:
            if "EncryptedPackage".encode("utf-16le") in data:
                raise EncryptedWorkbook("workbook is password-protected; export it without a password") from e
            raise NotASpreadsheet(str(e)) from e
        grids = []
        for sh in wb.sheets():
            _check_size(sh.nrows, sh.ncols)
            rows = []
            for r in range(sh.nrows):
                row = []
                for c in range(sh.ncols):
                    t, v = sh.cell_type(r, c), sh.cell_value(r, c)
                    row.append(xlrd.xldate_as_datetime(float(v), wb.datemode) if t == xlrd.XL_CELL_DATE else _cell(v) if t != xlrd.XL_CELL_EMPTY else None)
                rows.append(row)
            grids.append(rows)
        return grids
    text = None
    for enc in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None or "," not in text[:2000]:
        raise NotASpreadsheet("not an xlsx, xls or csv file")
    return [[[_cell(c) for c in r] for r in csv_rows(text)]]


def _find_header(grid, profile):
    want = {k: [_norm(n) for n in v] for k, v in profile.columns.items()}
    for i, row in enumerate(grid[:60]):
        cells = [_norm(c) if isinstance(c, str) else "" for c in row]
        cols = {}
        for key, names in want.items():
            for j, c in enumerate(cells):
                if c in names and j not in cols.values():
                    cols[key] = j
                    break
        if all(k in cols for k in REQUIRED):
            return i, cols
    return None, None


def _header_text(grid, upto):
    return " ".join(str(c) for r in grid[:upto] for c in r if c is not None)


def _score(profile, text):
    return sum(bool(re.search(p, text, re.I)) for p in profile.detect)


def detect_profile(text):
    """The profile whose detect patterns match the header text best, or None."""
    best = max(load_profiles(), key=lambda p: _score(p, text), default=None)
    return best if best is not None and _score(best, text) else None


def layout_changed(text):
    """The bank whose profile `detect` patterns hit this header text, for a file that no profile could read:
    the bank's export has most likely changed. None when no profile is named in it."""
    p = detect_profile(text)
    return p.name if p else None


def _parse_date(v, formats):
    if isinstance(v, (datetime, date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, str):
        s = v.strip().split(" ")[0]
        for f in formats:
            try:
                return datetime.strptime(s, f).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return None


def _description(text, wrap):
    lines = str(text).split("\n")
    if wrap == "indent":
        lines = [ln[1:] if ln.startswith(" ") else ln for ln in lines]
        joined = "".join(lines)
    else:
        joined = " ".join(lines)
    return " ".join(joined.split())


def pick_ref(v, desc, patterns):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    ref = str(v).strip() if v is not None else ""
    if not ref or re.fullmatch(r"0+", ref):
        for p in patterns:
            m = re.search(p, desc)
            if m:
                return m.group(1)
        return None
    return ref


def _read_rows(grid, hi, cols, profile):
    rows, issues, started, i = [], [], False, hi + 1
    current = None  # the row a continuation line belongs to; None after a row that was not read
    gap = False  # a blank row came since the last data row
    last_dated = None  # the last row with a date, found the first time a notice might be the footer
    get = lambda r, k: r[cols[k]] if k in cols and cols[k] < len(r) else None
    for i in range(hi + 1, len(grid)):
        r = grid[i]
        if all(c is None for c in r):
            gap = True
            continue
        d = _parse_date(get(r, "date"), profile.dates)
        if d is None:
            if not started:
                continue
            text = get(r, "description")
            if (get(r, "date") is None and text is not None and not DASHES.match(str(text))
                    and all(get(r, k) is None for k in ("debit", "credit", "balance"))):
                if gap or FOOTER_TEXT.search(str(text)):
                    if last_dated is None:
                        last_dated = max((k for k in range(hi + 1, len(grid)) if _parse_date(get(grid[k], "date"), profile.dates)),
                                         default=-1)
                    if i > last_dated:
                        break  # a notice under the data, not the end of a narration
                if current is not None:
                    current["raw"] += "\n" + str(text)  # narration continued on its own row
                continue
            break  # footer
        started, gap, current = True, False, None
        try:
            dr, cr, bal = (to_paise(get(r, k)) for k in ("debit", "credit", "balance"))
        except MoneyError as e:
            issues.append(f"row {i + 1}: {e}")
            continue
        if not dr and not cr:
            issues.append(f"row {i + 1}: no amount")
            continue
        if (dr or 0) < 0 or (cr or 0) < 0:
            issues.append(f"row {i + 1}: negative amount")
            continue
        current = {"txn_date": d, "raw": str(get(r, "description") or ""), "refcell": get(r, "ref"),
                   "debit_paise": dr or 0, "credit_paise": cr or 0, "balance_paise": bal, "sheet_row": i + 1}
        rows.append(current)
    for row in rows:
        row["description"] = _description(row.pop("raw"), profile.wrap) or "UNKNOWN"
        row["ref_no"] = pick_ref(row.pop("refcell"), row["description"], profile.refs)
    return rows, issues, i


def _controls(grid, start, cols, footer_rows=False):
    """Figures the bank prints after the data: a summary block, or a Total row under the columns."""
    out = {}
    for i in range(start, len(grid)):
        row = grid[i]
        texts = [str(c) for c in row if isinstance(c, str)]
        label = row[cols["description"]] if footer_rows and cols["description"] < len(row) else None
        if isinstance(label, str) and TOTAL_ROW.match(label.strip()):
            for key, col in (("debits", cols["debit"]), ("credits", cols["credit"])):
                if col < len(row) and row[col] is not None:
                    out[key] = to_paise(row[col])
        if isinstance(label, str) and CLOSING_ROW.match(label.strip()) and cols["balance"] < len(row) and row[cols["balance"]] is not None:
            out["closing"] = to_paise(row[cols["balance"]])
        if row and isinstance(row[0], str) and re.fullmatch(r"total", row[0].strip(), re.I):
            for key, col in (("debits", cols["debit"]), ("credits", cols["credit"])):
                if col < len(row) and row[col] is not None:
                    out[key] = to_paise(row[col])
        if any(re.search(r"statement summary", t, re.I) for t in texts):
            for j in range(i + 1, min(i + 10, len(grid) - 1)):
                labels = {c: k for c, v in enumerate(grid[j]) if isinstance(v, str)
                          for k, rx in LABELS.items() if rx.search(v.strip())}
                if not labels:
                    continue
                for c, k in labels.items():
                    v = grid[j + 1][c] if c < len(grid[j + 1]) else None
                    if v is not None:
                        out[k] = int(float(v)) if k in COUNTS else to_paise(v)
    return out


def reconcile(rows, controls):
    """Chain and footer checks, in date order whichever way the file is sorted."""
    checks = []
    if not rows:
        return checks, None
    chrono = [rows[i] for i in chain.chronological([r["txn_date"] for r in rows],
                                                   [r["credit_paise"] - r["debit_paise"] for r in rows],
                                                   [r["balance_paise"] for r in rows])]
    first = chrono[0]
    opening = None if first["balance_paise"] is None else first["balance_paise"] - first["credit_paise"] + first["debit_paise"]
    breaks, prev = [], controls.get("opening", opening)
    for r in chrono:
        if r["balance_paise"] is None:
            continue
        if prev is not None and prev + r["credit_paise"] - r["debit_paise"] != r["balance_paise"]:
            breaks.append(r["sheet_row"])
        prev = r["balance_paise"]
    checks.append({"name": "balance chain", "ok": not breaks, "expected": 0, "got": len(breaks), "rows": breaks})
    sums = {"debits": sum(r["debit_paise"] for r in rows), "credits": sum(r["credit_paise"] for r in rows),
            "dr_count": sum(1 for r in rows if r["debit_paise"]), "cr_count": sum(1 for r in rows if r["credit_paise"]),
            "closing": chrono[-1]["balance_paise"]}
    for key, got in sums.items():
        if key in controls:
            checks.append({"name": f"footer {key.replace('_', ' ')}", "ok": controls[key] == got, "expected": controls[key], "got": got})
    return checks, opening


def read_statement(data):
    """Parse a spreadsheet with a bank profile. None means no profile recognised it."""
    try:
        grids = read_grids(data)
    except NotASpreadsheet:
        return None
    best = None
    for grid in grids:
        for p in load_profiles():
            hi, cols = _find_header(grid, p)
            if hi is None:
                continue
            score = _score(p, _header_text(grid, hi))
            if score and (best is None or score > best[0]):
                best = (score, p, grid, hi, cols)
    if best is None:
        return None
    _, p, grid, hi, cols = best
    rows, issues, end = _read_rows(grid, hi, cols, p)
    controls = _controls(grid, end, cols, p.footer_rows)
    checks, opening = reconcile(rows, controls)
    block = [[str(c) for c in row if c is not None] for row in grid[:hi]]  # everything above the column header
    return Statement(p.name, rows, controls, checks, issues, opening, read_header(block, p.header))
