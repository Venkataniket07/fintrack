import io
import re
import zlib
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, cast

import pandas as pd

from . import config, sheets
from .money import to_paise

if TYPE_CHECKING:
    from pdfplumber.pdf import PDF

COLS = ["txn_date", "description", "ref_no", "debit", "credit", "balance"]

ALIASES = {
    "date": ["transactiondate", "txndate", "trandate", "transdate", "postdate", "postingdate", "date"],
    "desc": ["narration", "description", "particulars", "transactionremarks", "transactiondetails", "remarks", "details"],
    "ref": ["chqrefno", "chqno", "refno", "referenceno", "chequeno", "chequenumber", "reference", "utr", "instrumentno"],
    "debit": ["withdrawalamt", "withdrawalamount", "withdrawals", "withdrawal", "debitamount", "debit", "debits", "dramount", "dr"],
    "credit": ["depositamt", "depositamount", "deposits", "deposit", "creditamount", "credit", "credits", "cramount", "cr"],
    "balance": ["closingbalance", "balance", "runningbalance", "availablebalance", "bal"],
    "amount": ["amount", "transactionamount", "withdrawaldeposit", "depositwithdrawal"],
    "drcr": ["drcr", "crdr", "type", "transactiontype", "debitcredit"],
}

BANKS = [
    (r"hdfc", "HDFC"), (r"state bank|\bsbi\b", "SBI"), (r"icici", "ICICI"), (r"\baxis\b", "Axis"),
    (r"kotak", "Kotak"), (r"punjab national|\bpnb\b", "PNB"), (r"bank of baroda", "Bank of Baroda"),
    (r"canara", "Canara"), (r"idfc", "IDFC First"), (r"yes bank", "Yes Bank"),
    (r"union bank", "Union Bank"), (r"indian bank", "Indian Bank"), (r"indusind", "IndusInd"),
]

DATE_PAT = r"\d{1,2}[/\-. ](?:\d{1,2}|[A-Za-z]{3,9})[/\-. ]\d{2,4}"
DATE_FMTS = [
    "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d.%m.%Y", "%d-%b-%Y", "%d-%b-%y",
    "%d %b %Y", "%d %b %y", "%d-%B-%Y", "%d %B %Y", "%Y-%m-%d", "%d/%b/%Y", "%d/%b/%y",
]
CREDIT_HINT = re.compile(r"\b(CR|CREDIT|SALARY|DEPOSIT|REFUND|INTEREST|INT\.?PD|REVERSAL|CASHBACK)\b", re.I)


class PasswordRequired(Exception):
    pass


class TooManyPages(ValueError):
    def __init__(self, pages: int, limit: int) -> None:
        super().__init__(f"PDF has {pages} pages; the limit is {limit}")
        self.pages = pages
        self.limit = limit

    def __reduce__(self):
        return (TooManyPages, (self.pages, self.limit))  # it crosses from the reading child


class NoText(ValueError):
    """Every page is empty of words: a photo or a scan, which only OCR could read."""


class StreamTooLarge(ValueError):
    """A PDF stream inflates past `config.MAX_STREAM_BYTES`."""


class _CappedZlib:
    """Stands in for the `zlib` pdfminer inflates streams with: the same, but a stream that inflates past the
    limit raises `StreamTooLarge` instead of filling memory (a few hundred KB can hold gigabytes)."""

    def __getattr__(self, name):
        return getattr(zlib, name)

    @staticmethod
    def decompress(data, *_):
        limit = config.MAX_STREAM_BYTES
        inflater = zlib.decompressobj()
        out = inflater.decompress(data, limit + 1)
        if len(out) > limit:
            raise StreamTooLarge(f"a PDF stream inflates to more than {limit} bytes")
        if not inflater.eof:
            raise zlib.error("incomplete or truncated stream")
        return out


def limit_pdf_streams():
    import importlib

    module = importlib.import_module("pdfminer.pdftypes")
    if not isinstance(getattr(module, "zlib"), _CappedZlib):
        setattr(module, "zlib", _CappedZlib())


def _clean_header(s):
    s = re.sub(r"\([^()]*\)", "", str(s or "").lower())
    return re.sub(r"[^a-z0-9]", "", s)


def _text(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return " ".join(str(v).split())


def parse_date(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (pd.Timestamp, datetime)):
        return pd.Timestamp(v).strftime("%Y-%m-%d")
    s = _text(v)
    if not s:
        return None
    for cand in (s, s.split(" ")[0]):
        for fmt in DATE_FMTS:
            try:
                return datetime.strptime(cand, fmt).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return None


def parse_amount(v):
    """Return (abs_value | None, side 'dr'|'cr'|None)."""
    if v is None:
        return None, None
    if isinstance(v, (int, float)):
        return (None, None) if pd.isna(v) else (abs(float(v)), "dr" if v < 0 else None)
    s = _text(v).replace(",", "").replace("₹", "").replace("INR", "").replace("Rs.", "").strip()
    m = re.fullmatch(r"\(?(-?)\s*(\d+(?:\.\d+)?)\)?\s*(dr|cr)?\.?", s, re.I)
    if not m:
        return None, None
    side = m.group(3).lower() if m.group(3) else ("dr" if m.group(1) else None)
    return float(m.group(2)), side


def _ref(v):
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return _text(v) or None


def map_columns(row):
    cols, used = {}, set()
    cleaned = [_clean_header(c) for c in row]
    for key, names in ALIASES.items():
        for name in names:
            for j, c in enumerate(cleaned):
                if c == name and j not in used:
                    cols[key] = j
                    used.add(j)
                    break
            if key in cols:
                break
    return cols


def find_header(rows):
    for i, row in enumerate(rows[:80]):
        cols = map_columns(row)
        if "date" in cols and "desc" in cols and ("debit" in cols or "credit" in cols or "amount" in cols):
            return i, cols
    return None, None


def table_to_records(rows, continuation=False):
    hi, cols = find_header(rows)
    if hi is None or cols is None:
        return []

    def cell(row, k):
        j = cols.get(k)
        return row[j] if j is not None and j < len(row) else None

    recs = []
    for row in rows[hi + 1:]:
        row = list(row)
        d = parse_date(cell(row, "date"))
        if d is None:
            if continuation and recs and not _text(cell(row, "date")) and len(map_columns(row)) < 3:
                extra = _text(cell(row, "desc"))
                if extra and parse_amount(cell(row, "debit"))[0] is None and parse_amount(cell(row, "credit"))[0] is None:
                    recs[-1]["description"] += " " + extra
            continue
        debit = credit = 0.0
        amt = side = None
        if "debit" in cols or "credit" in cols:
            debit = parse_amount(cell(row, "debit"))[0] or 0.0
            credit = parse_amount(cell(row, "credit"))[0] or 0.0
        if "amount" in cols and debit == 0 and credit == 0:
            amt, side = parse_amount(cell(row, "amount"))
            dc = _text(cell(row, "drcr")).lower()
            if dc.startswith(("dr", "debit", "withdraw")) or dc == "d":
                side = "dr"
            elif dc.startswith(("cr", "credit", "deposit")) or dc == "c":
                side = "cr"
        b, bs = parse_amount(cell(row, "balance"))
        recs.append({
            "txn_date": d,
            "description": _text(cell(row, "desc")),
            "ref_no": _ref(cell(row, "ref")),
            "debit": debit,
            "credit": credit,
            "amt": amt,
            "side": side,
            "balance": (-b if bs == "dr" else b) if b is not None else None,
        })
    return recs


def finalize(recs):
    if not recs:
        return pd.DataFrame(columns=COLS)
    desc_order = recs[0]["txn_date"] > recs[-1]["txn_date"]
    order = range(len(recs) - 1, -1, -1) if desc_order else range(len(recs))
    prev = None
    for i in order:
        r = recs[i]
        if r.get("amt") and r["debit"] == 0 and r["credit"] == 0:
            side = r.get("side")
            if side is None and prev is not None and r["balance"] is not None:
                side = "cr" if r["balance"] > prev else "dr"
            elif side is None:
                side = "cr" if CREDIT_HINT.search(r["description"]) else "dr"
            r["credit" if side == "cr" else "debit"] = r["amt"]
        if r["balance"] is not None:
            prev = r["balance"]
    df = pd.DataFrame(recs, columns=COLS)
    df["ref_no"] = df["ref_no"].astype(object).where(df["ref_no"].notna(), None)
    df = df[(df["debit"] > 0) | (df["credit"] > 0)].reset_index(drop=True)
    df.loc[df["description"] == "", "description"] = "UNKNOWN"
    return df


def detect_bank(text):
    best = None
    for pat, name in BANKS:
        m = re.search(pat, text, re.I)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), name)
    return best[1] if best else None


def _sheet_rows(df):
    return [[None if (isinstance(x, float) and pd.isna(x)) else x for x in r] for r in df.values.tolist()]


def parse_excel(data, name):
    """Bank profile first (exact money, footer checks); generic column detection for other banks."""
    st = sheets.read_statement(data)
    if st is not None:
        return st.frame(), st.bank
    if name.lower().endswith(".csv"):
        text = data.decode("utf-8-sig", errors="replace")
        grids = [sheets.csv_rows(text)]
    else:
        raw = pd.read_excel(io.BytesIO(data), sheet_name=None, header=None, dtype=object)
        grids = [_sheet_rows(df) for df in raw.values()]
    recs, head_text = [], ""
    for rows in grids:
        head_text += " ".join(_text(c) for r in rows[:12] for c in r)
        recs += table_to_records(rows)
    df = finalize(recs)
    df.attrs["layout_changed"] = sheets.layout_changed(head_text)
    return df, detect_bank(head_text)


def _open_pdf(data: bytes, password: str | None) -> "PDF":
    """The PDF, open for reading. A missing or wrong password raises PasswordRequired."""
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    from pdfplumber.utils.exceptions import PdfminerException

    limit_pdf_streams()
    try:
        return pdfplumber.open(io.BytesIO(data), password=password)
    except PdfminerException as e:
        # pdfplumber 0.11 wraps the cause; a missing and a wrong password both raise PDFPasswordIncorrect
        if e.args and isinstance(e.args[0], PDFPasswordIncorrect):
            raise PasswordRequired("PDF is password protected or password is wrong") from e
        raise


def pdf_page_count(data: bytes, password: str | None = None) -> int:
    """How many pages the PDF has, without reading any of them."""
    with _open_pdf(data, password) as pdf:
        return len(pdf.pages)


def parse_pdf(data: bytes, password: str | None = None, max_pages: int | None = None,
              progress: Callable[[int, int], None] | None = None):
    """Read transactions by column position or ruled tables, with LiteParse as a fallback."""
    from pdfminer.psexceptions import PSException
    from pdfplumber.utils.exceptions import MalformedPDFException, PdfminerException

    from . import pdf_ocr

    pages_reported = 0

    def report(done: int, total: int) -> None:
        nonlocal pages_reported
        # A second pass can revisit pages already displayed by the preview job.
        pages_reported = min(total, max(pages_reported, done))
        if progress is not None:
            progress(pages_reported, total)

    report_page = report if progress is not None else None
    try:
        result = _read_pdf(data, password, max_pages, report_page)
    except (NoText, PdfminerException, MalformedPDFException, PSException, zlib.error) as e:
        if isinstance(e, PdfminerException) and e.args and isinstance(e.args[0], StreamTooLarge):
            raise e.args[0] from None
        if (statement := pdf_ocr.read_statement(data, password, max_pages, report_page)) is None:
            raise
    else:
        if not result[0].empty:
            return result
        statement = pdf_ocr.read_statement(data, password, max_pages, report_page)
        if statement is None:
            return result
    return statement.frame(), statement.bank or None


def _read_pdf(data: bytes, password: str | None, max_pages: int | None, progress: Callable[[int, int], None] | None):
    from . import pdf_layout

    with _open_pdf(data, password) as pdf:
        total = len(pdf.pages)
        if max_pages is not None and total > max_pages:
            raise TooManyPages(total, max_pages)
        pages = []
        for p in pdf.pages:
            pages.append([pdf_layout.Word(w["text"], w["x0"], w["x1"], w["top"], w["size"])
                          for w in p.extract_words(x_tolerance=1.5, y_tolerance=2, extra_attrs=["size"])])
            if progress is not None:
                progress(len(pages), total)
        if pages and not any(pages):
            raise NoText("the PDF has no text")
        st = pdf_layout.read_statement(pages)
        if st is not None:
            return st.frame(), st.bank or None
        rows = [row for p in pdf.pages for t in p.extract_tables() for row in t]
    head = " ".join(w.text for w in pages[0])[:800] if pages else ""
    df = finalize(table_to_records(rows, continuation=True)) if rows else pd.DataFrame(columns=COLS)
    df.attrs["layout_changed"] = sheets.layout_changed(head)
    return df, detect_bank(head) if pages else None


def paise_rows(df):
    """Exact rows for storage and golden files: integer paise, plus narration and reference."""
    out = []
    for r in df.itertuples():
        if "balance_paise" in df:
            dr, cr, bal = r.debit_paise, r.credit_paise, r.balance_paise
        else:  # a ruled-table PDF or an unknown bank: rupee floats
            dr, cr, bal = (None if pd.isna(x) else to_paise(x) for x in (r.debit, r.credit, r.balance))
        out.append({"txn_date": r.txn_date, "description": r.description, "ref_no": None if pd.isna(r.ref_no) else r.ref_no,
                    "debit_paise": int(dr or 0), "credit_paise": int(cr or 0),
                    "balance_paise": None if bal is None or bool(pd.isna(bal)) else int(bal)})
    return out


def parse_file(name: str, data: bytes, password: str | None = None, max_pages: int | None = None,
               progress: Callable[[int, int], None] | None = None) -> tuple[pd.DataFrame, str | None]:
    low = name.lower()
    # pandas' own type hints make what the two readers return a wide union, so the pair is stated once here.
    if low.endswith(".pdf"):
        return cast("tuple[pd.DataFrame, str | None]", parse_pdf(data, password, max_pages, progress))
    if low.endswith((".xlsx", ".xlsm", ".xls", ".csv")):
        return cast("tuple[pd.DataFrame, str | None]", parse_excel(data, name))
    raise ValueError(f"Unsupported file type: {name}")
