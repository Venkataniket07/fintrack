"""Row-level sanity checks on parsed statements (pure functions, no I/O)."""
import re

import pandas as pd

from . import chain
from .narration import MAX_NARRATION  # a longer narration is stored cut and flagged

LONG_NARRATION = 150
HEADER_JUNK = re.compile(r"page\s?no|date\s+transaction|tran\s+date|txn amt|statement\s?of|account\s?(no|branch)|custid", re.I)


def _paise(rupees) -> int:
    """A rupee float a reader took from the page, as the paise it holds: two decimals, so rounding is exact."""
    return 0 if pd.isna(rupees) else round(rupees * 100)


def balance_breaks(df):
    """Indexes where previous balance + credit - debit != balance (file order, either direction).

    Frames from the spreadsheet importer carry integer paise and are compared exactly, in the order the
    balance gives (a newest-first file, or rows of one day listed the other way). Others carry rupee floats, which
    are turned into paise first so a 1-paisa difference is a break too, and use the direction of the dates.
    """
    if df.empty or df["balance"].isna().all():
        return []
    exact = "balance_paise" in df
    if exact:  # integer paise: the order comes from the balance, see app/chain.py
        bals = [None if pd.isna(b) else int(b) for b in df["balance_paise"]]
        deltas = (df["credit_paise"] - df["debit_paise"]).astype(int).tolist()
        order = chain.chronological(df["txn_date"].tolist(), deltas, bals)
        return [df.index[i] for i in chain.breaks(order, deltas, bals)]
    desc = df["txn_date"].iloc[0] > df["txn_date"].iloc[-1]
    idx = list(df.index[::-1] if desc else df.index)
    out: list = []
    prev: int | None = None
    for i in idx:
        r = df.loc[i]
        if pd.isna(r["balance"]):
            continue
        bal = _paise(r["balance"])
        if prev is not None and prev + _paise(r["credit"]) - _paise(r["debit"]) != bal:
            out.append(i)
        prev = bal
    return out


def row_flags(df):
    """Per-row list of flag names for the review report."""
    flags = {i: [] for i in df.index}
    from_cells = "balance_paise" in df  # spreadsheet import: text is exactly what the bank wrote
    for i in balance_breaks(df):
        flags[i].append("balance-break")
    for i, r in df.iterrows():
        if r["debit"] > 0 and r["credit"] > 0:
            flags[i].append("debit+credit")
        cut = len(r["description"]) > MAX_NARRATION
        if cut:
            flags[i].append("long-narration")
        if from_cells:
            continue  # the leak heuristics below are for PDF text and misfire on real narrations
        if len(r["description"]) > LONG_NARRATION and not cut:
            flags[i].append("long-narration")
        if HEADER_JUNK.search(r["description"]):
            flags[i].append("header-text")
    return flags
