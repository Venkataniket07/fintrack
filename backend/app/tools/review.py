"""Parse one statement and write an HTML review report to compare with the original file.

    python -m app.tools.review <statement> [--password PW] [--out DIR] [--export-golden]

Report: totals, checks, flagged rows, every parsed row, and (PDF) the raw page text with the
date-led lines marked. Default output is <project>/review/ (git-ignored). --export-golden also
writes test-data/golden/<name>.json from the parsed rows; fix it by hand, and `pytest -m real` then
holds the parser to it.
"""
import argparse
import html
import io
import json
import re
from pathlib import Path

import pandas as pd

from .. import checks, money, narration, parsers
from ..categorize import categorize, load_categories

ROOT = Path(__file__).resolve().parents[3]
CSS = """body{font:13px system-ui,sans-serif;margin:24px;color:#1b1b1b}table{border-collapse:collapse;width:100%}
td,th{border:1px solid #ccc;padding:3px 6px;vertical-align:top}th{background:#f3f3f3;text-align:left}
td.n{text-align:right;font-variant-numeric:tabular-nums}.bad{background:#fde8e8}.ok{color:#176f2c}.warn{color:#b3261e;font-weight:600}
.flag{background:#b3261e;color:#fff;border-radius:3px;padding:0 4px;margin-right:3px;font-size:11px}
pre{background:#f7f7f7;padding:8px;overflow:auto}mark{background:#ffe9a8}details{margin:6px 0}"""


def raw_pages(data, password):
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data), password=password) as pdf:
        return [(p.extract_text() or "") for p in pdf.pages]


def date_lines(text):
    """Lines that start with a date, whether it is one word (`01/04/26`) or three (`01 Apr 2026`)."""
    out = []
    for ln in text.splitlines():
        m = re.match(rf"^\s*({parsers.DATE_PAT})\s", ln)
        if m and parsers.parse_date(m.group(1)):
            out.append(ln)
    return out


def build(name, data, password=None):
    df, bank = parsers.parse_file(name, data, password)
    pages = raw_pages(data, password) if name.lower().endswith(".pdf") else []
    return df, bank, pages


def render(name, df, bank, pages):
    flags = checks.row_flags(df) if len(df) else {}
    esc = html.escape
    out = [f"<!doctype html><meta charset=utf-8><title>{esc(name)}</title><style>{CSS}</style>", f"<h1>{esc(name)}</h1>"]

    n_dates = sum(len(date_lines(t)) for t in pages)
    dr, cr = (df.debit.sum(), df.credit.sum()) if len(df) else (0, 0)
    first = df.iloc[0] if len(df) else None
    opening = None if first is None or pd.isna(first.balance) else first.balance - first.credit + first.debit
    last = None if first is None or pd.isna(df.balance.iloc[-1]) else df.balance.iloc[-1]
    summary = [
        ("Bank detected", bank or "none"),
        ("Rows parsed", len(df)),
        ("Date range", f"{df.txn_date.min()} to {df.txn_date.max()}" if len(df) else "-"),
        ("Total debits", f"{dr:,.2f}"), ("Total credits", f"{cr:,.2f}"),
        ("Opening balance (derived from first row)", "-" if opening is None else f"{opening:,.2f}"),
        ("Closing balance (last row)", "-" if last is None else f"{last:,.2f}"),
    ]
    out.append("<h2>Totals</h2><table>" + "".join(f"<tr><th>{esc(k)}</th><td>{esc(str(v))}</td></tr>" for k, v in summary) + "</table>")
    out.append("<p>Compare these with the totals printed on the statement.</p>")

    recon = df.attrs.get("checks") or []
    if recon:
        money_keys = ("footer debits", "footer credits", "footer closing")
        show = lambda c, v: money.fmt(v) if c["name"] in money_keys else str(v)
        out.append("<h2>Footer totals printed by the bank</h2><table>" + "".join(
            f"<tr><th>{esc(c['name'])}</th><td class={'ok' if c['ok'] else 'warn'}>{'matches' if c['ok'] else 'MISMATCH'}</td>"
            f"<td>statement {esc(show(c, c['expected']))}, parsed {esc(show(c, c['got']))}</td></tr>" for c in recon) + "</table>")

    problems = [f"footer: {c['name']} does not match" for c in recon if not c["ok"] and c["name"] != "balance chain"]
    problems += [f"unreadable row: {i}" for i in df.attrs.get("issues") or []]
    if pages and n_dates != len(df):
        problems.append(f"PDF has {n_dates} date-led lines but {len(df)} rows were parsed")
    brk = checks.balance_breaks(df) if len(df) else []
    if brk:
        problems.append(f"{len(brk)} balance breaks (rows {', '.join(str(i + 1) for i in brk[:15])})")
    counts = {}
    for fl in flags.values():
        for f in fl:
            counts[f] = counts.get(f, 0) + 1
    problems += [f"{v} rows flagged {k}" for k, v in counts.items() if k != "balance-break"]
    if bank is None:
        problems.append("bank not detected")
    out.append("<h2>Checks</h2>" + ("<ul>" + "".join(f"<li class=warn>{esc(p)}</li>" for p in problems) + "</ul>" if problems
                                      else "<p class=ok>No problems found.</p>"))

    out.append("<h2>Parsed rows</h2><table><tr><th>#</th><th>Date</th><th>Narration</th><th>Debit</th><th>Credit</th>"
               "<th>Balance</th><th>Channel</th><th>Counterparty</th><th>Category</th><th>Flags</th></tr>")
    cats = load_categories()
    for i, r in df.iterrows():
        fl = flags.get(i, [])
        n = narration.parse(str(r.description))
        cat, _ = categorize(n, "credit" if r.credit > 0 and r.debit == 0 else "debit", cats)
        out.append(f"<tr class={'bad' if fl else ''}><td>{i + 1}</td><td>{r.txn_date}</td><td>{esc(r.description)}</td>"
                   f"<td class=n>{r.debit:,.2f}</td><td class=n>{r.credit:,.2f}</td>"
                   f"<td class=n>{'' if pd.isna(r.balance) else f'{r.balance:,.2f}'}</td>"
                   f"<td>{esc(n.channel or '')}</td><td>{esc(n.name or '')}</td><td>{esc(cat or '')}</td>"
                   f"<td>{''.join(f'<span class=flag>{f}</span>' for f in fl)}</td></tr>")
    out.append("</table>")

    if pages:
        out.append("<h2>Raw page text</h2>")
        for n, t in enumerate(pages, 1):
            body = "\n".join(f"<mark>{esc(ln)}</mark>" if ln in set(date_lines(t)) else esc(ln) for ln in t.splitlines())
            out.append(f"<details><summary>Page {n} ({len(date_lines(t))} date-led lines)</summary><pre>{body}</pre></details>")
    return "\n".join(out)


def golden_rows(df):
    """Exact rows for a golden file: integer paise, plus narration and reference."""
    out = []
    for r in df.itertuples():
        if "balance_paise" in df:
            dr, cr, bal = r.debit_paise, r.credit_paise, r.balance_paise
        else:  # a ruled-table PDF or an unknown bank: rupee floats
            dr, cr, bal = (x if pd.isna(x) else round(x * 100) for x in (r.debit, r.credit, r.balance))
        out.append({"txn_date": r.txn_date, "description": r.description, "ref_no": None if pd.isna(r.ref_no) else r.ref_no,
                    "debit_paise": int(dr), "credit_paise": int(cr), "balance_paise": None if pd.isna(bal) else int(bal)})
    return out


def golden(name, bank, df, password):
    return {"statement": name, "password": password, "bank": bank, "rows": golden_rows(df)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("file")
    ap.add_argument("--password")
    ap.add_argument("--out", default=str(ROOT / "review"))
    ap.add_argument("--export-golden", action="store_true")
    a = ap.parse_args(argv)
    p = Path(a.file)
    df, bank, pages = build(p.name, p.read_bytes(), a.password)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    target = out / (p.stem + ".html")
    target.write_text(render(p.name, df, bank, pages), encoding="utf-8")
    print(f"{len(df)} rows -> {target}")
    if a.export_golden:
        g = ROOT / "test-data" / "golden"
        g.mkdir(parents=True, exist_ok=True)
        (g / (p.stem + ".json")).write_text(json.dumps(golden(p.name, bank, df, a.password), indent=1), encoding="utf-8")
        print(f"golden draft -> {g / (p.stem + '.json')} (correct it by hand)")
    return target


if __name__ == "__main__":
    main()
