import hashlib

import pandas as pd


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _paise(row, name):
    p = row.get(f"{name}_paise")
    if p is not None and not pd.isna(p):
        return int(p)
    v = row.get(name)
    return None if v is None or pd.isna(v) else round(v * 100)


def dedupe_key(row, account):
    """Identity of a transaction within an account, the same whichever file it came from.

    Date, amounts and running balance in paise. The narration is left out when the balance is known,
    because a PDF and a spreadsheet of the same period word it differently (and a PDF may carry
    header text), so including it would double-count a statement imported in both formats. Without
    a balance the normalised narration is the only tie-breaker left. `_occ` numbers identical rows.
    """
    bal = _paise(row, "balance")
    base = "|".join(
        [
            str(account or ""),
            row["txn_date"],
            str(_paise(row, "debit") or 0),
            str(_paise(row, "credit") or 0),
            str(bal) if bal is not None else " ".join(row["description"].lower().split()),
            str(row.get("_occ", 0)),
        ]
    )
    return hashlib.sha1(base.encode()).hexdigest()
