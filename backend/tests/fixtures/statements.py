"""Synthetic statements (invented names/numbers) in the layouts of the two reference banks.

One list of rows per bank is the single source of truth: every renderer and the expected
results in tests/README come from it. Money is integer paise.
"""
import csv
import io
import textwrap
from dataclasses import dataclass
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet

HDFC_OPENING = 5_000_000
INDIAN_OPENING = 5_000_000


@dataclass
class Row:
    d: date
    narr: str
    dr: int = 0
    cr: int = 0
    bal: int = 0
    ref: str = ""


def _sheet(wb: Workbook) -> Worksheet:
    ws = wb.active
    assert isinstance(ws, Worksheet)
    return ws


def _build(opening, items):
    bal, out = opening, []
    for d, narr, dr, cr, *ref in items:
        bal += cr - dr
        out.append(Row(d, narr, dr, cr, bal, ref[0] if ref else ""))
    return out


def _upi(name, vpa, ifsc, ref, note="PAYMENT FROM PHONE"):
    return f"UPI-{name}-{vpa}-{ifsc}-{ref}-{note}"


def hdfc_rows():
    d = date
    items = [
        (d(2026, 7, 1), _upi("SWIGGY", "SWIGGY@YBL", "YESB0YBLUPI", "428157026989", "ORDER"), 45000, 0, "0000428157026989"),
        (d(2026, 7, 1), "NEFT CR-ACME0000001-ACME CORP LTD-TEST USER ONE-SALARY JUN", 0, 7_500_000, "0000000000000001"),
        (d(2026, 7, 2), _upi("RAVI KUMAR", "RAVIK@OKAXIS", "UTIB0000001", "428157026990", "RENT"), 1_200_000, 0, "0000428157026990"),
        (d(2026, 7, 3), "ATW-000123-TEST BRANCH ATM CASH WITHDRAWAL", 500_000, 0, "0000000000000123"),
        (d(2026, 7, 4), "ACH D- BAJAJ FINANCE LTD-EMI 001", 350_000, 0, "0000000000000456"),
        (d(2026, 7, 4), _upi("ZOMATO", "ZOMATO@HDFCBANK", "HDFC0000001", "428157026991", "ORDER"), 62050, 0, "0000428157026991"),
        (d(2026, 7, 4), _upi("ZOMATO", "ZOMATO@HDFCBANK", "HDFC0000001", "428157026995", "ORDER"), 62050, 0, "0000428157026995"),
        (d(2026, 7, 8), "IMPS-428200000001-TEST USER ONE-INDB-XXXXXXX1234-SELF TRANSFER", 1_000_000, 0, "0000428200000001"),
        (d(2026, 7, 10), _upi("AMAZON PAY", "AMAZONPAY@APL", "UTIB0000001", "428157026992", "ORDER"), 129_900, 0, "0000428157026992"),
        (d(2026, 7, 15), "INT.PD:01-04-2026 TO 30-06-2026", 0, 31_240, "0000000000000789"),
        (d(2026, 7, 20), _upi("BIGBASKET", "BIGBASKET@ICICI", "ICIC0000001", "428157026993", "GROCERY"), 184_075, 0, "0000428157026993"),
        (d(2026, 7, 25), _upi("AMAZON PAY", "AMAZONPAY@APL", "UTIB0000001", "428157026994", "REFUND"), 0, 29_900, "0000428157026994"),
        (d(2026, 8, 1), "NEFT CR-ACME0000001-ACME CORP LTD-TEST USER ONE-SALARY JUL", 0, 7_500_000, "0000000000000002"),
        (d(2026, 8, 2), _upi("NETFLIX", "NETFLIX@AXISBANK", "UTIB0000001", "428157026996", "SUBSCRIPTION"), 64900, 0, "0000428157026996"),
    ]
    for i, day in enumerate((5, 12, 19, 26)):  # repeated autopay lines
        items.append((d(2026, 8, day), _upi("AUTOPAY-ICCL", "ICCLMF@YBL", "YESB0YBLUPI", f"4281570270{i:02d}", "COLLECT REQUEST FR"),
                      50000, 0, f"00004281570270{i:02d}"))
    items.sort(key=lambda x: x[0])
    return _build(HDFC_OPENING, items)


def indian_rows():
    d = date
    items = [
        (d(2026, 4, 2), "UBIN0000001/TEST SENDER ONE/XXXXX11111/sender1@axl/UPI/426100000001/Rent share", 0, 1_500_000),
        (d(2026, 4, 5), "HDFC0000001/ZOMATO/XXXXX22222/zomato@hdfcbank/UPI/426100000002/UPI", 85000, 0),
        (d(2026, 4, 8), "CASH DEP/TESTBRANCH/Deposit by SELF", 0, 10_000_000),
        (d(2026, 4, 9), "Txn Amt. 1,00,000.00 Charges. .59 /NEFT/ABCD/TESTN0000001 9876543210/Test Person//Fund Transfer", 10_000_000, 0),
        (d(2026, 4, 15), "NACH0000000000000001 CANFIN HOMES LTD DEP TFR", 1_250_000, 0),
        (d(2026, 4, 18), "UTIB0000001/CRED Club/XXXXX33333/cred.club@axisb/UPI/426100000003/Payment", 420_000, 0),
        (d(2026, 4, 22), "INTEREST CREDIT", 0, 18_550),
        (d(2026, 4, 25), "ICIC0000001/Swiggy Instamart/XXXXX44444/swiggy@icici/UPI/426100000004/Groceries", 132_000, 0),
        (d(2026, 5, 2), "UBIN0000001/TEST SENDER ONE/XXXXX11111/sender1@axl/UPI/426100000005/Rent share", 0, 1_500_000),
        (d(2026, 5, 6), "SBIN0000001/TEST PERSON TWO/XXXXX55555/person2@oksbi/UPI/426100000006/Dinner", 95000, 0),
        (d(2026, 5, 11), "ATM WDL TEST BRANCH 000321", 300_000, 0),
        (d(2026, 5, 16), "KKBK0000001/HDFC Ergo General Insurance Co/XXXXX /hdfcergo.bdpg@hdfcbank/UPI/426100000007/Premium", 780_000, 0),
    ]
    return _build(INDIAN_OPENING, items)


SBI_OPENING = 4_000_000


def sbi_rows():
    """Includes a cash deposit passed straight out, and an auto-sweep to the user's own deposit."""
    d = date
    items = [
        (d(2026, 7, 4), "DEP TFR   IMPS/412300000001/TESTONE-XX001-TBNK", 0, 1_845_700),
        (d(2026, 7, 5), "DEBIT   ACHDr NACH00000000000001 TESTLENDER", 1_845_700, 0),
        (d(2026, 8, 2), "DEP TFR   UPI/CR/412400000002/TESTPERSON/TBNK/test@upi", 0, 98_450),
        (d(2026, 8, 23), "CSH DEP (CDM)   CDM0000001TESTBR", 0, 270_000),
        (d(2026, 8, 23), "WDL TFR   UPI/DR/412400000003/TESTSHOP/TBNK/shop@upi", 270_000, 0),
        (d(2026, 9, 13), "DEP TFR   NEFT*TEST0000001*TESTN00000000001*TEST PERSON TWO", 0, 15_000_000),
        (d(2026, 9, 17), "SWEEP TFR DR   00000001 TO 00001 TESTBR", 15_500_000, 0),  # leaves 35,984.50: >= 35,000, 5,000 units swept
        (d(2026, 9, 22), "DEBIT   ATMCard AMC  123456*7890", 41_300, 0),
        (d(2026, 9, 25), "INTEREST CREDIT", 0, 12_400),
    ]
    return _build(SBI_OPENING, items)


UNION_OPENING = 3_000_000


def union_rows():
    """The Tran Id is the row's reference. One narration is long enough to wrap, one is an interest credit."""
    d = date
    items = [
        (d(2026, 4, 3), "UPI/426200000001/DR/TEST SHOP ONE/UBIN0000001/shop1@upi", 45_000, 0, "S10000001"),
        (d(2026, 4, 5), "UPI/426200000002/CR/TEST PERSON ONE/UBIN0000001/person1@upi/Rent share", 0, 1_200_000, "S10000002"),
        (d(2026, 4, 9), "UPI/426200000003/DR/TEST PERSON TWO WITH A LONG NAME/UBIN0000001/person2@upi/Dinner", 123_450, 0, "T10000003"),
        (d(2026, 4, 30), "000000000000001:Int.Pd:01-01-2026 to 31-03-2026", 0, 18_525, "T10000004"),
        (d(2026, 5, 2), "UPI/426200000004/DR/TEST SHOP TWO/UBIN0000001/shop2@upi", 9_990, 0, "U10000005"),
        (d(2026, 5, 7), "NEFT/426200000005/CR/TEST EMPLOYER LTD/UBIN0000001/Salary", 0, 7_500_000, "U10000006"),
        (d(2026, 5, 12), "UPI/426200000006/DR/TEST SHOP THREE/UBIN0000001/shop3@upi", 1_234_567, 0, "V10000007"),
    ]
    return _build(UNION_OPENING, items)


BOB_OPENING = 2_500_000


def bob_rows():
    """Descriptions of one, two, three and four lines when printed; a UPI row, a NEFT row, an interest credit."""
    d = date
    items = [
        (d(2026, 4, 1), "NEFT/TESTN00000001/TEST EMPLOYER LTD", 0, 5_500_000),
        (d(2026, 4, 3), "UPI/426300000001/10:15:30/TEST SHOP ONE/shop1@testbank", 45_000, 0),
        (d(2026, 4, 3), "UPI/426300000002/18:40:05/TEST PERSON ONE/9999900001@testbank", 120_000, 0),
        (d(2026, 4, 9), "UPI/426300000003/09:05:12/TEST PERSON TWO WITH A LONG NAME/person2.long.vpa@testbank/DINNER", 0, 80_000),
        (d(2026, 4, 15), "IMPS/426300000004/TEST PERSON THREE/TESTBANK/XXXXXX0002/RENT SHARE AND SOME LONGER TEXT TO WRAP", 0, 1_500_000),
        (d(2026, 4, 30), "INT.PD:01-01-2026 TO 31-03-2026", 0, 12_340),
        (d(2026, 5, 2), "UPI/426300000005/21:00:00/TEST SHOP TWO/shop2@testbank", 9_990, 0),
        (d(2026, 5, 6), "ATM WDL TEST BRANCH 000321", 300_000, 0),
        (d(2026, 5, 7), "UPI/426300000006/07:30:45/TEST SHOP THREE/shop3@testbank", 1_234_567, 0),
    ]
    return _build(BOB_OPENING, items)


AXIS_OPENING = 0


def axis_rows():
    """Opens at zero and goes negative on the first row, as the sample statement does. Narrations of one and of
    several lines; a cheque number on one row; a UPI, an IMPS, a NEFT, a cash withdrawal, a POS purchase and an interest credit."""
    d = date
    items = [
        (d(2026, 4, 2), "100000000001 Loan Disbursement Debit", 7_100_000, 0),
        (d(2026, 4, 5), "UPI/P2A/426400000001/TEST PERSON ONE/Rent share", 0, 8_000_000),
        (d(2026, 4, 9), "UPI/P2M/426400000002/TEST SHOP ONE/shop1@testbank/Groceries and household things", 45_000, 0),
        (d(2026, 4, 12), "CWDR/TEST BRANCH ATM/000321", 300_000, 0),
        (d(2026, 4, 20), "NEFT/TESTN00000001/TEST EMPLOYER LTD/Salary", 0, 5_500_000),
        (d(2026, 4, 28), "IMPS/P2A/426400000003/TEST PERSON TWO/Dinner", 120_000, 0),
        (d(2026, 4, 30), "Int.Pd:01-01-2026 to 31-03-2026", 0, 12_340),
        (d(2026, 5, 3), "PUR/TEST SHOP TWO/426400000004", 9_990, 0),
        (d(2026, 5, 6), "CLG/TEST PAYEE ONE", 1_234_567, 0, "000123"),
        (d(2026, 5, 20), "NEFT/TESTN00000002/TEST EMPLOYER LTD/Salary", 0, 5_500_000),
    ]
    return _build(AXIS_OPENING, items)


def fmt(p):  # 1,234,567.89
    return f"{p / 100:,.2f}"


def fmt_in(p):  # 12,34,567.89
    s, frac = f"{abs(p) / 100:.2f}".split(".")
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return f"{s}.{frac}"


def wrap(s, n):
    return [s[i:i + n] for i in range(0, len(s), n)] or [""]


HDFC_HEAD = ["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"]


def _hdfc_table(rows):
    out = []
    for r in rows:
        ds = r.d.strftime("%d/%m/%y")
        out.append([ds, r.narr, r.ref, ds, r.dr / 100 if r.dr else None, r.cr / 100 if r.cr else None, r.bal / 100])
    return out


def hdfc_xlsx(rows, descending=False):
    wb = Workbook()
    ws = _sheet(wb)
    for line in (["HDFC BANK LIMITED"], ["Statement of account"], ["Account No : 50100000000001  IFSC: HDFC0000001"], []):
        ws.append(line)
    ws.append(HDFC_HEAD)
    body = _hdfc_table(rows)
    for line in body[::-1] if descending else body:
        ws.append(line)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


EDGE_OPENING = 1_000_000


def same_day_rows():
    """Four days with the shapes that trip a reader: two equal cafe payments and a salary on one day, a
    payment taken, refunded and taken again (the first and third agree on date, amount and balance), and a
    single row. Oldest first, with a true running balance."""
    d = date
    return _build(EDGE_OPENING, [
        (d(2026, 7, 1), "UPI-TEST CAFE ONE-PAYMENT", 25_000, 0),
        (d(2026, 7, 1), "UPI-TEST CAFE ONE-PAYMENT", 25_000, 0),
        (d(2026, 7, 1), "NEFT CR-TEST EMPLOYER-PAY", 0, 500_000),
        (d(2026, 7, 2), "IMPS-TEST SHOP-PAYMENT", 40_000, 0),
        (d(2026, 7, 2), "IMPS-TEST SHOP-REFUND", 0, 40_000),
        (d(2026, 7, 2), "IMPS-TEST SHOP-PAYMENT", 40_000, 0),
        (d(2026, 7, 5), "ATM WDL TEST BRANCH", 200_000, 0),
    ])


def newest_day_first(rows):
    """Days newest first with each day's rows still oldest first, as a sort on the date column alone gives."""
    days = {}
    for r in rows:
        days.setdefault(r.d, []).append(r)
    return [r for day in sorted(days, reverse=True) for r in days[day]]


def edge_xlsx(rows, wrapped=None, notice=None, blank_before_notice=False, balances=True):
    """The plain HDFC column set with the rows written in the order given. `wrapped` maps a written row
    index to the lines its narration continues on (own rows, nothing in the other columns); `notice` is
    text left under the last row in the narration column, after a blank row when asked."""
    wb = Workbook()
    ws = _sheet(wb)
    for line in (["HDFC BANK LIMITED"], ["Statement of account"], ["Account No : 50100000000001  IFSC: HDFC0000001"], []):
        ws.append(line)
    ws.append(HDFC_HEAD)
    for k, r in enumerate(rows):
        ds = r.d.strftime("%d/%m/%y")
        ws.append([ds, r.narr, r.ref, ds, r.dr / 100 if r.dr else None, r.cr / 100 if r.cr else None,
                   r.bal / 100 if balances else None])
        for more in (wrapped or {}).get(k, []):
            ws.append([None, more, None, None, None, None, None])
    if notice:
        if blank_before_notice:
            ws.append([])
        ws.append([None, notice, None, None, None, None, None])
    return _save(wb)


def hdfc_csv(rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["HDFC BANK LIMITED"])
    w.writerow(HDFC_HEAD)
    for r in _hdfc_table(rows):
        w.writerow([fmt(round(v * 100)) if isinstance(v, float) else ("" if v is None else v) for v in r])
    return buf.getvalue().encode()


def _save(wb):
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def hdfc_statement_xlsx(rows, descending=False):
    """HDFC netbanking layout: header block, column header on row 21, a row of asterisks, data (text
    dates, float amounts), asterisks, then STATEMENT SUMMARY with the totals the bank prints."""
    wb = Workbook()
    ws = _sheet(wb)
    ws["A1"] = "HDFC BANK Ltd."
    ws["E5"] = "Account Branch :TEST BRANCH 01"
    ws["A6"] = "MR      TEST USER ONE"
    ws["E15"] = "Account No :50100000000001"
    ws["E18"] = "RTGS/NEFT IFSC :HDFC0000001"
    ws["A16"] = "Statement From  :  01/07/2026         To  :  30/09/2026"
    for j, h in enumerate(HDFC_HEAD):
        ws.cell(21, j + 1, h)
    for j in range(7):
        ws.cell(22, j + 1, "*" * 12)
    r0 = 23
    for k, r in enumerate(rows[::-1] if descending else rows):
        ds = r.d.strftime("%d/%m/%y")
        for j, v in enumerate([ds, r.narr, r.ref, ds, r.dr / 100 if r.dr else None, r.cr / 100 if r.cr else None, r.bal / 100]):
            ws.cell(r0 + k, j + 1, v)
    e = r0 + len(rows)
    for j in range(7):
        ws.cell(e, j + 1, "*" * 12)
    ws.cell(e + 2, 1, "STATEMENT SUMMARY  :-")
    for c, t in ((1, "Opening Balance"), (5, "Debits"), (6, "Credits"), (7, "Closing Bal")):
        ws.cell(e + 3, c, t)
    for c, v in ((1, HDFC_OPENING / 100), (5, sum(r.dr for r in rows) / 100), (6, sum(r.cr for r in rows) / 100), (7, rows[-1].bal / 100)):
        ws.cell(e + 4, c, v)
    ws.cell(e + 6, 5, "Dr Count")
    ws.cell(e + 6, 6, "Cr Count")
    ws.cell(e + 7, 5, float(sum(1 for r in rows if r.dr)))
    ws.cell(e + 7, 6, float(sum(1 for r in rows if r.cr)))
    ws.cell(e + 9, 1, "Generated On: 21-Oct-2026 12:00")
    ws.cell(e + 12, 1, "---  End Of Statement ---")
    return _save(wb)


def indian_statement_xlsx(rows):
    """Indian Bank layout: merged banner, key/value block, real dates, numeric amounts, balance as
    text with three decimals and a CR suffix, a Total row, a footnote."""
    wb = Workbook()
    ws = _sheet(wb)
    ws.title = "Account Statement"
    ws.merge_cells("A1:F3")
    for r, (k, v, k2, v2) in enumerate([
        ("A/C Holder Name", "Test User One", "Bank Name", "Indian Bank"),
        ("Address 1", "1 Test Road", "IFSC CODE", "IDIB000T001"),
        ("Address 2", "Testville", "Branch Name", "TESTBRANCH"),
        ("Address 3", "Testcity", "Account Number", "XXXXXXXX"),
    ], start=5):
        for col, val in ((1, k), (2, v), (5, k2), (6, v2)):
            ws.cell(r, col, val)
    ws.cell(15, 1, "Statement Date : Wed Oct 21 12:00:00 IST 2026")
    ws.merge_cells("A15:F15")
    for j, h in enumerate(["Txn Date", "Description", "Cheque No", "Debit Amount", "Credit Amount", "Balance"]):
        ws.cell(16, j + 1, h)
    for k, r in enumerate(rows):
        ws.cell(17 + k, 1, datetime(r.d.year, r.d.month, r.d.day)).number_format = "mm-dd-yy"
        ws.cell(17 + k, 2, r.narr)
        if r.dr:
            ws.cell(17 + k, 4, r.dr / 100).number_format = "###,##0.00"
        if r.cr:
            ws.cell(17 + k, 5, r.cr / 100).number_format = "###,##0.00"
        ws.cell(17 + k, 6, f"{r.bal / 100:.3f} CR")
    t = 17 + len(rows)
    ws.cell(t, 1, "Total")
    ws.cell(t, 4, sum(r.dr for r in rows) / 100)
    ws.cell(t, 5, sum(r.cr for r in rows) / 100)
    ws.cell(t + 3, 1, "NEFT: National Electronic Fund Transfer")
    return _save(wb)


def sbi_statement_xlsx(rows):
    """SBI layout: everything is text, each description is cut in two halves joined by a newline and
    a one-space indent (mid-word), the reference column is empty, and Statement Summary follows."""
    wb = Workbook()
    ws = _sheet(wb)
    ws.title = "sheet"
    ws["A2"] = "Mr. Test User One\ntest.user.one@example.invalid"
    ws["B2"] = "State Bank of India  \nTest Branch"
    ws["B9"] = "Account Number  :  10000000001"
    ws["A4"] = "Date of Statement  :  21-10-2026"
    ws["B4"] = "Branch Code  :  00001"
    ws["A5"] = f"Clear Balance  :  {fmt_in(rows[-1].bal)}CR"
    ws["A7"] = "MOD Bal   :  3,20,000.00CR"
    ws["B11"] = "IFSC Code  :  SBIN0000001"
    ws["A17"] = "Statement From  :  01-07-2026  to  30-09-2026"
    for j, h in enumerate(["Date", "Details", "Ref No/Cheque No", "Debit", "Credit", "Balance"]):
        ws.cell(18, j + 1, h)
    for k, r in enumerate(rows):
        half = (len(r.narr) + 1) // 2
        ws.cell(19 + k, 1, r.d.strftime("%d/%m/%Y"))
        ws.cell(19 + k, 2, " " + r.narr[:half] + "\n " + r.narr[half:])
        ws.cell(19 + k, 4, f"{r.dr / 100:.2f}" if r.dr else None)
        ws.cell(19 + k, 5, f"{r.cr / 100:.2f}" if r.cr else None)
        ws.cell(19 + k, 6, f"{r.bal / 100:.2f}")
    e = 19 + len(rows) + 1
    ws.cell(e, 1, "Statement Summary : 01-07-2026  To  30-09-2026")
    for c, h in enumerate(["Brought Forward (₹)", "Dr Count", "Cr Count", "Total Debits (₹)", "Total Credits (₹)", "Closing Balance (₹)"], 1):
        ws.cell(e + 1, c, h)
    vals = [f"{fmt_in(SBI_OPENING)}CR", str(sum(1 for r in rows if r.dr)), str(sum(1 for r in rows if r.cr)),
            fmt_in(sum(r.dr for r in rows)), fmt_in(sum(r.cr for r in rows)), f"{fmt_in(rows[-1].bal)}CR"]
    for c, v in enumerate(vals, 1):
        ws.cell(e + 2, c, v)
    ws.cell(e + 4, 1, "This is a computer generated statement and does not require a signature.")
    return _save(wb)


AXIS_HEAD = ["Tran Date", "Chq No", "Particulars", "Debit", "Credit", "Balance", "Init. Br"]
AXIS_ACCOUNT_LINE = "Statement of Axis Account No :100000000001 for the period (From : 01-04-2026 To : 31-05-2026)"


def axis_branch(n):
    return f"{1320 + n % 3:04d}"


def axis_totals(rows):
    return sum(r.dr for r in rows), sum(r.cr for r in rows), AXIS_OPENING + sum(r.cr - r.dr for r in rows)


def axis_statement_xlsx(rows):
    """The sample statement's table as a sheet: a header block, an OPENING BALANCE row with no date, the rows with
    dd-mm-yyyy text dates and an empty cell for the unused side, then TRANSACTION TOTAL and CLOSING BALANCE rows."""
    wb = Workbook()
    ws = _sheet(wb)
    for line in (["TEST USER ONE"], ["Joint Holder :- -"], ["1 TEST STREET, TEST AREA"], ["TEST CITY", None, None, None, None, "Customer No :100000001"],
                 [None, None, None, None, None, "Scheme :SAVINGS-TEST"], [None, None, None, None, None, "Currency :INR"],
                 [AXIS_ACCOUNT_LINE], []):
        ws.append(line)
    ws.append(AXIS_HEAD)
    ws.append([None, None, "OPENING BALANCE", None, None, AXIS_OPENING / 100, None])
    for n, r in enumerate(rows):
        ws.append([r.d.strftime("%d-%m-%Y"), r.ref or None, r.narr, r.dr / 100 if r.dr else None, r.cr / 100 if r.cr else None,
                   r.bal / 100, axis_branch(n)])
    dr, cr, closing = axis_totals(rows)
    ws.append([None, None, "TRANSACTION TOTAL", dr / 100, cr / 100, None, None])
    ws.append([None, None, "CLOSING BALANCE", None, None, closing / 100, None])
    return _save(wb)


def _canvas(password):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    return buf, canvas.Canvas(buf, pagesize=A4, encrypt=password)


def hdfc_pdf(rows, password=None, per_page=9):
    """Boxed column layout, header block and footer notes on every page, narration hard-wrapped
    mid-word. The last row of a page keeps its first line there and continues on the next page."""
    buf, c = _canvas(password)
    bounds = [27, 72, 285, 355, 425, 485, 545, 592]
    pages = [rows[i:i + per_page] for i in range(0, len(rows), per_page)]
    carry: list[str] = []
    for pn, chunk in enumerate(pages, 1):
        c.setFont("Courier", 7)
        c.drawString(28, 40, "*Closing balance includes funds earmarked for hold and uncleared funds")
        c.drawString(28, 30, "HDFC BANK LIMITED Registered Office Address: Test House, Test Road")
        y = 810
        for line in (f"Page No.: {pn}", "HDFC BANK LIMITED", "Account Branch : TEST BRANCH 01", "Address : 1 TEST ROAD",
                     "City : TESTCITY 500001", "MR TEST USER ONE", "Cust ID : 100000001   Account No : 50100000000001",
                     "RTGS/NEFT IFSC: HDFC0000001 MICR:500240001", "From : 01/07/2026 To : 30/09/2026 Statement of account"):
            c.drawString(30, y, line)
            y -= 10
        top = y - 2
        y -= 10
        if pn == 1:
            for x, t in zip(bounds, ("Date", "Narration", "Chq./Ref.No.", "ValueDt", "WithdrawalAmt.", "DepositAmt.", "ClosingBalance")):
                c.drawString(x + 2, y, t)
            y -= 6
            c.line(bounds[0], y, bounds[-1], y)
            y -= 10
        for ln in carry:
            c.drawString(bounds[1] + 2, y, ln)
            y -= 9
        carry = []
        for k, r in enumerate(chunk):
            ds = r.d.strftime("%d/%m/%y")
            lines = wrap(r.narr, 30)
            c.drawString(bounds[0] + 2, y, ds)
            c.drawString(bounds[2] + 2, y, r.ref)
            c.drawString(bounds[3] + 2, y, ds)
            if r.dr:
                c.drawRightString(bounds[5] - 3, y, fmt(r.dr))
            if r.cr:
                c.drawRightString(bounds[6] - 3, y, fmt(r.cr))
            c.drawRightString(bounds[7] - 3, y, fmt(r.bal))
            if pn < len(pages) and k == len(chunk) - 1 and len(lines) > 1:
                lines, carry = lines[:1], lines[1:]
            for ln in lines:
                c.drawString(bounds[1] + 2, y, ln)
                y -= 9
            y -= 4
        bottom = y
        for x in bounds:
            c.line(x, top, x, bottom)
        c.line(bounds[0], top, bounds[-1], top)
        c.line(bounds[0], bottom, bounds[-1], bottom)
        if pn == len(pages):
            y -= 14
            c.drawString(30, y, "STATEMENT SUMMARY :-")
            c.drawString(30, y - 10, "Opening Balance  Dr Count  Cr Count  Debits  Credits  Closing Bal")
            tot_dr, tot_cr = sum(r.dr for r in rows), sum(r.cr for r in rows)
            c.drawString(30, y - 20, f"{fmt(HDFC_OPENING)}  {sum(1 for r in rows if r.dr)}  {sum(1 for r in rows if r.cr)}  "
                                     f"{fmt(tot_dr)}  {fmt(tot_cr)}  {fmt(rows[-1].bal)}")
        c.showPage()
    c.save()
    return buf.getvalue()


def sbi_pdf(rows, per_page=6):
    """SBI layout: no header text over the columns, the transaction type on a line above the date
    line, the rest of the narration wrapped at spaces, a '-' in the empty cheque, debit and credit
    cells, amounts centred in their columns."""
    buf, c = _canvas(None)
    pages = [rows[i:i + per_page] for i in range(0, len(rows), per_page)]
    for pn, chunk in enumerate(pages, 1):
        c.setFont("Helvetica", 8)
        y = 810
        if pn == 1:
            for line in ("Account Statement", "State Bank of India", "Mr. Test User One",
                         "Date of Statement : 21-10-2026", "Clear Balance : 17,838.05CR", "+MOD Bal : 3,20,000.00CR",
                         "Account Number : 10000000001", "IFSC Code : SBIN0000001",
                         "Statement From : 01-07-2026 to 30-09-2026"):
                c.drawString(60, y, line)
                y -= 12
        else:
            c.drawString(500, y, "Balance")
            y -= 12
        y -= 20
        for r in chunk:
            label, _, rest = r.narr.partition("   ")  # the transaction type is printed above the date line
            if not rest:
                label, rest = "", r.narr
            lines = textwrap.wrap(rest, 30, break_on_hyphens=False)  # at spaces; a longer token is cut
            if label:
                c.drawString(138, y, label)
                y -= 6
            c.drawString(27, y, r.d.strftime("%d/%m/%Y"))
            c.drawString(82, y, r.d.strftime("%d/%m/%Y"))
            c.drawCentredString(352, y, "-")
            c.drawCentredString(412, y, fmt(r.dr) if r.dr else "-")
            c.drawCentredString(482, y, fmt(r.cr) if r.cr else "-")
            c.drawCentredString(554, y, fmt(r.bal))
            for ln in lines:
                c.drawString(138, y, ln)
                y -= 10
            y -= 8
        c.drawString(27, 30, "Page %d of %d" % (pn, len(pages)))
        c.showPage()
    c.save()
    return buf.getvalue()


def indian_pdf(rows, password=None, per_page=8):
    """No table lines. Date | details | Debits | Credits | Balance as 'INR x' or '-'. Header repeats per page."""
    buf, c = _canvas(password)
    pages = [rows[i:i + per_page] for i in range(0, len(rows), per_page)]
    tot_cr, tot_dr = sum(r.cr for r in rows), sum(r.dr for r in rows)
    for pn, chunk in enumerate(pages, 1):
        c.setFont("Courier", 7)
        y = 810
        if pn == 1:
            # Two blocks as the bank prints them: labels at the left with right-aligned values (a long
            # name wraps onto the next slot), the summary figures in a column on the right.
            c.drawString(30, y, "ACCOUNT STATEMENT")
            c.drawString(30, y - 10, f"Last {len(rows)} Transactions")
            c.drawString(30, y - 20, "ACCOUNT DETAILS")
            c.drawString(300, y - 20, "ACCOUNT SUMMARY")
            y -= 30
            details = [("Account Holder Name", "Test User"), ("", "One"), ("Account Type", "Savings"), ("", ""),
                       ("Account Number", "1000000001"), ("", ""), ("Branch Name", "TESTBRANCH"), ("", ""),
                       ("IFSC", "IDIB000T001"), ("", ""), ("Account Currency", "INR")]
            summary = {1: f"Opening Balance INR {fmt(INDIAN_OPENING)}", 3: f"Total Credits + INR {fmt(tot_cr)}",
                       5: f"Total Debits - INR {fmt(tot_dr)}", 7: f"Ending Balance INR {fmt(rows[-1].bal)}"}
            for k, (label, value) in enumerate(details):
                c.drawString(30, y, label)
                c.drawRightString(250, y, value)
                if k in summary:
                    c.drawString(300, y + 3, summary[k])  # a little off the left lines, like the real layout
                y -= 10
            c.drawString(30, y, "ACCOUNT ACTIVITY")
            y -= 10
        else:
            c.drawString(30, y, f"Page {pn}")
            y -= 12
        c.drawString(30, y, "Date")
        c.drawString(95, y, "Transaction Details")
        c.drawString(270, y, "Debits")
        c.drawString(350, y, "Credits")
        c.drawString(450, y, "Balance")
        y -= 12
        for r in chunk:
            lines = wrap(r.narr, 24)
            c.drawString(30, y, r.d.strftime("%d %b %Y"))
            c.drawString(95, y, lines[0])
            c.drawString(270, y, f"INR {fmt(r.dr)}" if r.dr else "-")
            c.drawString(350, y, f"INR {fmt(r.cr)}" if r.cr else "-")
            c.drawString(450, y, f"INR {fmt(r.bal)}")
            for ln in lines[1:]:
                y -= 9
                c.drawString(95, y, ln)
            y -= 13
        c.showPage()
    c.save()
    return buf.getvalue()


def union_pdf(rows, password=None, per_page=4):
    """Date | Tran Id | Remarks | Amount(Dr/Cr) | Balance(Cr), the amount's side in a suffix; no opening balance is
    printed. Remarks wrap at 30 characters; the header block and column titles repeat per page."""
    buf, c = _canvas(password)
    pages = [rows[i:i + per_page] for i in range(0, len(rows), per_page)]
    for pn, chunk in enumerate(pages, 1):
        c.setFont("Courier", 7)
        y = 810
        if pn == 1:
            c.drawString(30, y, "Union Bank of India")
            c.drawString(30, y - 10, "MR TEST USER ONE")
            c.drawString(30, y - 20, "Account Number 1000000001  IFSC UBIN0000001")
            c.drawString(30, y - 30, f"Statement Period {rows[0].d.strftime('%d-%m-%Y')} to {rows[-1].d.strftime('%d-%m-%Y')}")
            y -= 50
        c.drawString(30, y, "Date")
        c.drawString(90, y, "Tran Id")
        c.drawString(150, y, "Remarks")
        c.drawRightString(470, y, "Amount( )")
        c.drawRightString(560, y, "Balance( )")
        y -= 12
        for r in chunk:
            lines = wrap(r.narr, 30)
            amount, side = (r.dr, "Dr") if r.dr else (r.cr, "Cr")
            c.drawString(30, y, r.d.strftime("%d-%m-%Y"))
            c.drawString(90, y, r.ref)
            c.drawString(150, y, lines[0])
            c.drawRightString(470, y, f"{amount / 100:.2f}({side})")
            c.drawRightString(560, y, f"{r.bal / 100:.2f}(Cr)")
            for ln in lines[1:]:
                y -= 9
                c.drawString(150, y, ln)
            y -= 13
        c.drawString(30, 30, f"Page {pn} of {len(pages)}")
        c.showPage()
    c.save()
    return buf.getvalue()


def bob_pdf(rows, password=None, per_page=4):
    """Sr.No, Transaction Date, Value Date, Description, Cheque Number, Debit, Credit, Balance, `-` for an empty side.
    The description is centred on the line that holds the date and the amounts (one line above, a tail below),
    wrapped mid-token at 34 characters. The first line is the opening balance, with no amount. Titles, a
    timestamp line and a page note repeat per page."""
    buf, c = _canvas(password)
    entries = [(rows[0].d, "Opening Balance", 0, 0, BOB_OPENING)] + [(r.d, r.narr, r.dr, r.cr, r.bal) for r in rows]
    pages = [entries[i:i + per_page] for i in range(0, len(entries), per_page)]
    sr = 0
    for pn, chunk in enumerate(pages, 1):
        c.setFont("Courier", 7)
        y = 800
        if pn == 1:
            c.drawString(30, y, "Bank of Baroda")
            c.drawString(120, y - 14, f"Account Statement from {rows[0].d.strftime('%d-%m-%Y')} to {rows[-1].d.strftime('%d-%m-%Y')}")
            c.drawString(66, y - 40, "Account Name")  # each label has its value on the line below it
            c.drawString(530, y - 40, "Branch Name")
            c.drawString(26, y - 54, "TEST USER ONE")
            c.drawString(500, y - 54, "TEST BRANCH")
            c.drawString(60, y - 76, "Account Number")
            c.drawString(540, y - 76, "IFSC")
            c.drawString(26, y - 90, "1000000001")
            c.drawString(500, y - 90, "BARB0TEST01")
            y -= 120
        for x, title in ((30, "Sr.No"), (46, "Transaction Date"), (91, "Value Date"), (137, "Description"), (340, "Cheque Number")):
            c.drawString(x, y, title)
        for x, title in ((426, "Debit"), (492, "Credit"), (571, "Balance")):
            c.drawRightString(x, y, title)
        y -= 26
        for d, narr, dr, cr, bal in chunk:
            sr += 1
            lines = wrap(narr, 34)
            n = len(lines)
            for i, ln in enumerate(lines):  # centred on the line of figures
                c.drawString(137, y + (n - 1) * 4.3 - i * 8.6, ln)
            c.drawRightString(36, y, str(sr))
            c.drawString(46, y, d.strftime("%d-%m-%Y"))
            if narr != "Opening Balance":
                c.drawString(91, y, d.strftime("%d-%m-%Y"))
            c.drawRightString(426, y, fmt_in(dr) if dr else "-")
            c.drawRightString(492, y, fmt_in(cr) if cr else "-")
            c.drawRightString(571, y, fmt_in(bal))
            y -= max(n, 2) * 8.6 + 13.4
        c.drawString(385, 60, chunk[0][0].strftime("%d/%m/%Y") + " 10:30:00 Page")
        c.drawString(268, 30, f"Page {pn} of {len(pages)}")
        c.showPage()
    c.save()
    return buf.getvalue()


def axis_pdf(rows, password=None, per_page=4, footer_of=None, branch_x=510):
    """Tran Date | Chq No | Particulars | Debit | Credit | Balance | Init. Br in a ruled table. An empty side is blank,
    amounts have no thousands separators, the opening balance is printed as `.00`, and the branch code follows the
    balance. Particulars wrap at spaces. The statement ends with TRANSACTION TOTAL and CLOSING BALANCE; `footer_of`
    gives the rows those figures are added up from, when a test wants them to disagree with the rows printed. `branch_x`
    is where the branch code starts; right after the balance, as the bank prints it, it is closer than a word space."""
    buf, c = _canvas(password)
    pages = [rows[i:i + per_page] for i in range(0, len(rows), per_page)]
    total_dr, total_cr, closing = axis_totals(footer_of if footer_of is not None else rows)
    n = 0
    for pn, chunk in enumerate(pages, 1):
        c.setFont("Courier", 7)
        y = 810
        if pn == 1:
            left = ["TEST USER ONE", "Joint Holder :- -", "1 TEST STREET, TEST AREA", "TEST CITY", "TESTSTATE", "500001"]
            right = {3: "Customer No :100000001", 4: "Scheme :SAVINGS-TEST", 5: "Currency :INR"}
            for k, text in enumerate(left):
                c.drawString(30, y, text)
                if k in right:
                    c.drawRightString(565, y, right[k])
                y -= 11
            y -= 8
            c.drawString(60, y, AXIS_ACCOUNT_LINE)
            y -= 20
        top = y + 9
        for x, title in ((30, "Tran Date"), (82, "Chq No"), (130, "Particulars"), (510, "Init. Br")):
            c.drawString(x, y, title)
        for x, title in ((340, "Debit"), (410, "Credit"), (490, "Balance")):
            c.drawRightString(x, y, title)
        y -= 14
        if pn == 1:
            c.drawString(130, y, "OPENING BALANCE")
            c.drawRightString(490, y, ".00" if AXIS_OPENING == 0 else f"{AXIS_OPENING / 100:.2f}")
            y -= 16
        for r in chunk:
            lines = textwrap.wrap(r.narr, 30, break_on_hyphens=False)
            c.drawString(30, y, r.d.strftime("%d-%m-%Y"))
            c.drawString(82, y, r.ref)
            c.drawString(130, y, lines[0])
            if r.dr:
                c.drawRightString(340, y, f"{r.dr / 100:.2f}")
            if r.cr:
                c.drawRightString(410, y, f"{r.cr / 100:.2f}")
            c.drawRightString(490, y, f"{r.bal / 100:.2f}")
            c.drawString(branch_x, y, axis_branch(n))
            n += 1
            for ln in lines[1:]:
                y -= 9
                c.drawString(130, y, ln)
            y -= 15
        if pn == len(pages):
            c.drawString(130, y, "TRANSACTION TOTAL")
            c.drawRightString(340, y, f"{total_dr / 100:.2f}")
            c.drawRightString(410, y, ".00" if total_cr == 0 else f"{total_cr / 100:.2f}")
            y -= 16
            c.drawString(130, y, "CLOSING BALANCE")
            c.drawRightString(490, y, f"{closing / 100:.2f}")
            y -= 12
        for x in (26, 78, 126, 346, 416, 496, 540):  # the ruled table
            c.line(x, top, x, y + 4)
        for yy in (top, y + 4):
            c.line(26, yy, 540, yy)
        if pn == len(pages):
            c.drawString(30, y - 50, "Unless the constituent notifies the bank immediately of any discrepancy found by him/her in this")
            c.drawString(30, y - 60, "statement of Account, it will be taken that he/she has found the account correct.")
            c.drawString(30, y - 80, "Legends :")
            c.drawString(30, y - 90, "CWDR - Cash Withdrawal through ATM    PUR - POS purchase    Int.pd - Interest paid to customer")
            c.drawString(200, y - 110, "++++ End of Statement ++++")
        c.drawString(30, 30, f"Page {pn} of {len(pages)}")
        c.showPage()
    c.save()
    return buf.getvalue()
