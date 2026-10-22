# Format notes

Rules the parser relies on, per bank. **Status** says whether I saw it in a real file or inferred it. Correct anything wrong here; the tests follow.

## HDFC

| # | Rule | Evidence | Status |
|---|---|---|---|
| H1 | PDF columns: Date, Narration, Chq./Ref.No., Value Dt, Withdrawal Amt., Deposit Amt., Closing Balance. Dates are dd/mm/yy. | `HDFC.pdf` page 1 | seen |
| H2 | Each transaction line has one amount (withdrawal or deposit) plus the balance. Debit or credit comes from the balance movement. | Prototype over 256 rows: 0 balance breaks | seen |
| H3 | Narrations wrap at about 30 characters, in the middle of words (a VPA or name can be split). Continuation lines start with no date. Join them without a separator. | Page 1 narrations | seen, join rule to confirm |
| H4 | Ref numbers are 16 digits with leading zeros. | Page 1 | seen |
| H5 | The address and account block repeats at the top of every page; the column header row appears on page 1 only; "STATEMENT SUMMARY" ends the last page. | Pages 1, 2, 25 | seen |
| H6 | `extract_tables()` returns one table per page whose cells each hold a whole column of text, so the text-line path must be used. | F11 | seen |
| H7 | Spreadsheet export (`.xls`, binary): one sheet. Header block, column header on row 21, a row of asterisks, data, a row of asterisks, then `STATEMENT SUMMARY` (opening, debits, credits, closing; Dr and Cr counts on a second label row). Same column names as the PDF. | `HDFC Bank.xls`: 256 rows, all six summary figures match the parsed rows | seen |
| H8 | In the spreadsheet dates are text `dd/mm/yy`, amounts are floats, an empty side is an empty cell, the reference is a 16-character string (one is all zeros, one starts `EPR`), and narrations are one line, at most 100 characters. | `HDFC Bank.xls` | seen. Six narrations are exactly 100 characters, so the export may truncate; **not checked against the PDF** |
| H9 | In the PDF text the reference and value date sit in the middle of the first line, between the narration and the amounts. The old date regex ate the last two digits of the reference, so `ref_no` was wrong on all 256 rows. | PDF text path vs spreadsheet | seen; fixed: the reference is read by position, 256 of 256 match |
| H10 | PDF amounts are right-aligned in their columns. The empty side is blank, with no `-`. | Word positions, all pages | seen |
| H11 | Narrations wrap by line width. Some breaks fall mid-word and some at a space, and the PDF does not render the space at a break. Joining with no separator (`pdf_wrap: none`) gives 80 of 256 narrations exactly as in the spreadsheet; the other 176 differ only by that lost space. A narration can carry on past a page break, to the top of the next page. | PDF vs spreadsheet | seen. The lost space cannot be recovered from the PDF |
| H12 | On 2 rows the reference is printed so close to a long narration that it touches it. It is split off by its x position. | PDF vs spreadsheet | seen |

## Indian Bank

| # | Rule | Evidence | Status |
|---|---|---|---|
| I1 | PDF has no table lines. Columns: Date (dd Mon yyyy), Transaction Details, Debits, Credits, Balance. | `Indian Bank.pdf` page 1 | seen |
| I2 | Amount columns read `INR x`; an empty side is `-`. | Page 1 | seen |
| I3 | Narrations wrap at about 22 to 24 characters, mid-word. | Page 1 | seen |
| I4 | A narration can contain an amount in Indian grouping ("Txn Amt. 3,35,350.00 Charges"). It is not a column. | NEFT rows | seen |
| I5 | The column header line repeats on later pages. | Inferred from header text found inside narrations | **inferred** |
| I6 | Page 1 has an account summary: opening balance, total credits, total debits, ending balance. Use it to cross-check totals. | Page 1 | seen |
| I7 | Spreadsheet export (`.xlsx`): one sheet `Account Statement`. Merged empty banner A1:F3, key/value block (holder, bank name, IFSC, masked account number), a `Statement Date` line, column header `Txn Date, Description, Cheque No, Debit Amount, Credit Amount, Balance`, data, a `Total` row (debit and credit totals under their columns), a footnote. | `Indian Bank.xlsx`: 19 rows, Total row matches | seen |
| I8 | Dates are real datetimes at midnight, amounts are numbers formatted `###,##0.00`, and the balance is **text** with three decimals and a suffix (`171703.170 CR`). The cheque column is empty. | Same file | seen |
| I9 | The spreadsheet has no `INR` token (F3 is PDF-only). The UPI/IMPS reference is inside the description (`/UPI/<12 digits>/`); 15 of 19 rows have one. | Same file | seen |
| I10 | The PDF Indian Bank statement covers Apr to Sep; the spreadsheet covers 27 Jul to 19 Oct. Only 14 rows overlap, so only those can be compared across formats. | Both files | seen |
| I12 | PDF amounts are left-aligned behind `INR`, and an empty side is `-`. Rows are top-aligned: the date line comes first and the narration continues below it. Narrations break mid-word (`pdf_wrap: none`) and lose the space at some breaks. | Word positions; PDF vs spreadsheet over the 14 shared rows | seen |
| I13 | The spreadsheet appends the same trailing `/Remark...` field to every description, and the PDF does not print it. A PDF narration is therefore the start of the spreadsheet's (12 of 14). The other 2 rows are worded differently in the two formats, for example a NEFT line where only the PDF prints "Txn Amt. ... Charges". | PDF vs spreadsheet | seen |
| I11 | An encrypted xlsx (password-protected) was seen in `test-data/` earlier. It is an OLE container with `EncryptionInfo` and `EncryptedPackage`. The importer reports it as encrypted; decrypting needs an extra dependency and is not supported. | Earlier file, since removed | seen |

## SBI

| # | Rule | Evidence | Status |
|---|---|---|---|
| S1 | Spreadsheet export (`.xlsx`): one sheet named `sheet`. Rows 1 to 16 are a "Label : value" block in merged cells (holder, branch, IFSC, balances, product, status). Column header `Date, Details, Ref No/Cheque No, Debit, Credit, Balance` on row 18. After the data: `Statement Summary` with brought forward, Dr count, Cr count, total debits, total credits, closing (Indian grouping, `CR` suffix). | `SBI Bank.xlsx`: 15 rows, all six summary figures match | seen |
| S2 | Every value is text: dates `dd/mm/yyyy`, amounts like `18457.00` (no separators), balance without a suffix. The reference column is empty; IMPS, UPI and NEFT references are inside the description. | Same file | seen |
| S3 | Each description is cut into two near-equal halves joined by a newline; every line has a one-space indent. Re-join with no separator after dropping one leading space per line (`INTERES` / `T CREDIT` is `INTEREST CREDIT`). | 15 of 15 cells; the PDF shows the same text unbroken | seen |
| S4 | Header `Clear Balance` and `MOD Bal` are as of the download date, not the statement period. Do not validate against them. | Clear balance differs from the period's closing balance | seen |
| S5 | `DEP TFR` is an ordinary inbound transfer (IMPS, UPI-CR, NEFT), not money from the deposit. `WDL TFR` is the outbound twin. `CSH DEP (CDM)` is a cash deposit. | Reference formats in the rows; one NEFT row matches an Indian Bank debit | seen |
| S6 | `SWEEP TFR DR` is the auto sweep into the user's own deposit (MOD). The swept amount is a multiple of 5,000 and the balance left is at least 35,000, as the scheme requires. | One row | seen |
| S7 | A reverse sweep (credit back on a shortfall) has not appeared, so its label is unknown. The user says maturity renews automatically and credits nothing. | None seen | **unknown** |
| S8 | The PDF has no readable header text over the columns. Amounts are centred in their columns, and the empty cheque, debit and credit cells hold `-`. Columns are learned from the positions of the amounts. | `SBI.pdf` word positions | seen |
| S9 | In the PDF the transaction type (`DEP TFR`, `DEBIT`, ...) is printed on a line about 7 pt above the date line; the rest of the narration starts on the date line and wraps below it at about 12 pt. A line closer to a row than 0.8 of the usual line pitch belongs to the row below it. Narrations wrap at spaces (`pdf_wrap: space`): 8 of 15 match the spreadsheet exactly and 7 differ only by spacing. | PDF vs spreadsheet, 15 rows | seen |
| S10 | A token longer than the line, such as a NEFT `*`-separated reference, is cut mid-token, and the space join puts a space inside it. 1 of 15 references is lost this way. | PDF vs spreadsheet | seen, not fixed |

## Both

| # | Rule | Status |
|---|---|---|
| B1 | Rows may be oldest-first or newest-first; the balance check runs in date order either way. | by design |
| B2 | Same-day duplicate lines are real transactions and are kept (they differ by ref number and running balance). | by design |
| B3 | File type comes from the content (`PK` is xlsx, `D0 CF 11 E0` is xls), never the extension. A file named `.xlsx` was really `.xls`. | seen |
| B4 | The bank's own footer totals are the first check on every spreadsheet import, then the balance chain. | by design |
| B5 | The PDF text path, when forced, gives the right rows for all three banks except one each: the first row's side on HDFC and SBI (F16) and the phantom credit on Indian Bank (F1). | seen, compared with the spreadsheets; superseded by B6 |
| B6 | The PDF reader (`app/pdf_layout.py`) reads by column position. A row is a line that starts with a date and ends with amount cells. Each row's amount columns come from the alignment (left, right or centred) that groups the amounts most tightly: rightmost is the balance, then credit, then debit. Wrapped narration lines count only inside the description column, so headers, footers and summaries are dropped. Against the spreadsheets: HDFC 256 of 256 rows, Indian Bank 14 of 14 and SBI 15 of 15 shared rows match on date, debit, credit and balance. All three balance chains pass, including the first row, against the opening balance the PDF prints. | seen; `pytest -m real` holds it |
