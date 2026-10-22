# Indian banking reference

Background for FinTrack. The `indian-banking-finance` skill gives the short rules and points here, and the `banking-lookup` agent answers questions from this file. Facts marked **seen** come from the real statements and are recorded in [format-notes.md](format-notes.md). Facts marked **general** are public banking knowledge to confirm against a real file before relying on them.

## Money and dates
- Indian grouping is `3,35,350.00`: the last three digits, then pairs. `1 lakh = 1,00,000` and `1 crore = 1,00,00,000`. Display with this grouping and store without separators.
- Date formats: `dd/mm/yy` (HDFC), `dd/mm/yyyy` (SBI, Indian Bank) and `dd Mon yyyy` (PDFs). Store ISO `YYYY-MM-DD`, and never guess `mm/dd`.
- The financial year runs from 1 April to 31 March. Tax-year reports group by financial year, not calendar year.
- A balance may carry a suffix: `CR` (credit, the normal case) or `DR` (overdrawn). Strip it, then sign the amount.
- The **value date** (when interest counts) can differ from the **transaction date** (when it posted). Order and dedupe by the transaction date.

## Payment rails and their narrations
| Rail | Typical narration content | Reference |
|---|---|---|
| UPI | `UPI/DR` or `UPI/CR`, a 12-digit RRN, payee or payer name, VPA (`name@bank`), the remitter's bank | 12-digit RRN (**seen** in all three banks) |
| IMPS | `IMPS`, 12-digit reference, remitter or beneficiary name, masked account | 12 digits (**seen**) |
| NEFT | `NEFT`, IFSC of the other bank, UTR, name | UTR, alphanumeric (**seen**: SBI `NEFT*<IFSC>*<UTR>*name`) |
| RTGS | like NEFT, for 2 lakh and above | UTR, 22 characters (**general**) |
| Cheque | cheque number in its own column | cheque number |
| ATM / POS / cash | `ATM WDL`, `POS`, `CSH DEP (CDM)` for a cash deposit machine | none |
| ECS / NACH / mandate | `ACH D-`, `NACH`, an EMI or SIP debit | mandate id (**general**) |
| Charges | `SMS CHARGES`, `ATM CHARGES`, `ANNUAL FEE`, GST at 18% on charges | none |

## Statement structure
- Rows can be oldest-first or newest-first. The balance-continuity check runs in date order either way.
- Two same-day transactions with the same amount and narration are both real and are both kept. The running balance tells them apart.
- Banks print **control totals**: opening balance, total debits, total credits, closing balance and counts. Reconciling them catches dropped and invented rows that a continuity check alone can miss.
- Header balances such as "Clear Balance" or "MOD Bal" are as of the download date, not the end of the statement period. Never validate the statement against them.
- Password-protected PDFs and encrypted xlsx files are common. Report the file by name, and never store the password.
- The details of each reference bank (HDFC, Indian Bank, SBI) are in [format-notes.md](format-notes.md).

## Deposits, interest and tax (general)
- Savings interest is usually credited quarterly (`INTEREST CREDIT`) and is income. Report totals only. Don't give tax advice or quote deduction limits from memory.
- FD and RD interest is taxed yearly, and banks may deduct TDS above a threshold. A `TDS` line is tax already paid, not spending.
- Closing an FD early carries a penalty on the rate. This matters for reports on deposits, not for import.
