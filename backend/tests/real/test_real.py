"""Hold the parser to hand-checked golden files built from real statements (local only).

Make a draft with `python -m app.tools.review ../test-data/X.pdf --export-golden`, correct
test-data/golden/X.json against the statement, then run `pytest -m real`.
"""
import json
from pathlib import Path

import pytest

from app import parsers
from app.tools.review import golden_rows

DATA = Path(__file__).resolve().parents[3] / "test-data"
GOLDEN = sorted((DATA / "golden").glob("*.json")) if (DATA / "golden").exists() else []

pytestmark = pytest.mark.real


@pytest.mark.parametrize("path", GOLDEN or [None], ids=lambda p: p.stem if p else "no-golden-files")
def test_matches_golden(path):
    if path is None:
        pytest.skip("no golden files in test-data/golden")
    g = json.loads(path.read_text(encoding="utf-8"))
    src = DATA / g["statement"]
    if not src.exists():
        pytest.skip(f"{g['statement']} missing")
    df, bank = parsers.parse_file(src.name, src.read_bytes(), g.get("password"))
    if g.get("bank"):
        assert bank == g["bank"]
    got = golden_rows(df)
    assert len(got) == len(g["rows"])
    assert got == g["rows"]
    # spreadsheets carry the bank's own footer totals; they must still reconcile
    if "checks" in df.attrs:
        assert [c["name"] for c in df.attrs["checks"] if not c["ok"]] == []


# PDF against the spreadsheet golden of the same account: (pdf, rows in both, narrations that agree,
# references equal). A narration agrees when the PDF text is the start of the spreadsheet's, ignoring
# the spaces a wrapped line loses (the Indian Bank spreadsheet appends a "/Remark" field the PDF does
# not print). Counts are aggregate facts about the files. The exceptions: 2 Indian Bank narrations
# that the bank words differently in the two formats, and one SBI NEFT reference cut by a wrapped line.
PDF_PAIRS = {
    "HDFC Bank": ("HDFC.pdf", 256, 256, 256),
    "Indian Bank": ("Indian Bank.pdf", 14, 12, 14),
    "SBI Bank": ("SBI.pdf", 15, 15, 14),
}


def _key(r):
    return (r["txn_date"], r["debit_paise"], r["credit_paise"], r["balance_paise"])


def _squash(text):
    return "".join(text.split())


@pytest.mark.parametrize("stem", PDF_PAIRS)
def test_pdf_matches_spreadsheet_golden(stem):
    path = DATA / "golden" / f"{stem}.json"
    pdf, overlap, same_text, same_ref = PDF_PAIRS[stem]
    if not path.exists() or not (DATA / pdf).exists():
        pytest.skip(f"{stem}: golden file or PDF missing")
    g = json.loads(path.read_text(encoding="utf-8"))
    df, bank = parsers.parse_file(pdf, (DATA / pdf).read_bytes())
    assert bank == g["bank"]
    assert df.attrs["issues"] == []
    assert [c["name"] for c in df.attrs["checks"] if not c["ok"]] == []
    sheet = {_key(r): r for r in g["rows"]}
    pairs = [(r, sheet[_key(r)]) for r in golden_rows(df) if _key(r) in sheet]
    assert len(pairs) == overlap
    assert sum(_squash(b["description"]).startswith(_squash(a["description"])) for a, b in pairs) == same_text
    assert sum(a["ref_no"] == b["ref_no"] for a, b in pairs) == same_ref
    if overlap == len(g["rows"]):  # the PDF covers the whole statement: same rows, same order
        assert [_key(r) for r in golden_rows(df)] == [_key(r) for r in g["rows"]]


# Which header fields are found in each real file (see docs/format-notes.md): only which, never the
# values. A spreadsheet and the PDF of the same bank must agree on every field both give.
HEADER_FIELDS = {
    "HDFC Bank.xls": {"holder_name", "period_from", "period_to"},
    "HDFC.pdf": {"holder_name", "account_no_masked", "period_from", "period_to"},
    "Indian Bank.xlsx": {"holder_name"},
    "Indian Bank.pdf": {"holder_name", "account_no_masked"},
    "SBI Bank.xlsx": {"holder_name", "account_no_masked", "period_from", "period_to", "mod_balance_paise",
                      "mod_balance_date"},
    "SBI.pdf": {"holder_name", "account_no_masked", "period_from", "period_to", "mod_balance_paise",
                "mod_balance_date"},
}


def _header(name):
    if not (DATA / name).exists():
        pytest.skip(f"{name} missing")
    return parsers.parse_file(name, (DATA / name).read_bytes())[0].attrs["header"]


@pytest.mark.parametrize("name", HEADER_FIELDS)
def test_header_fields_found(name):
    h = _header(name)
    assert {k for k, v in vars(h).items() if v is not None} == HEADER_FIELDS[name]


@pytest.mark.parametrize("sheet,pdf", [("HDFC Bank.xls", "HDFC.pdf"), ("Indian Bank.xlsx", "Indian Bank.pdf"),
                                       ("SBI Bank.xlsx", "SBI.pdf")])
def test_header_agrees_between_spreadsheet_and_pdf(sheet, pdf):
    a, b = vars(_header(sheet)), vars(_header(pdf))
    assert all(a[k] == b[k] for k in a if a[k] is not None and b[k] is not None)
