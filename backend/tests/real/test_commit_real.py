"""Commit the three real spreadsheets through the service (local only; run with `pytest -m real`).
Only counts are asserted, and nothing from the statements is printed or copied."""

import hashlib
import json
from pathlib import Path

import pytest

from app import config
from app.repo import accounts, transactions
from app.repo.db import connect
from app.services import imports, preview

DATA = Path(__file__).resolve().parents[3] / "test-data"

pytestmark = pytest.mark.real

# F19: rows in each spreadsheet, and the golden file that holds them
SHEETS = {"HDFC Bank.xls": 256, "Indian Bank.xlsx": 19, "SBI Bank.xlsx": 15}


@pytest.mark.parametrize("name", SHEETS)
def test_a_real_spreadsheet_commits_with_the_counts_the_preview_showed(
        name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = DATA / name
    if not path.exists():
        pytest.skip(f"{name} is not in test-data")
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    preview.forget_all()
    conn = connect(str(tmp_path / "real.db"))
    try:
        data = path.read_bytes()
        p = preview.preview_file(conn, path.name, data, None, None)
        assert p.rows == SHEETS[name] and p.balance.status == "pass" and p.balance.problem_count == 0
        assert p.bank is not None
        first = imports.commit(conn, imports.CommitRequest(
            p.token, new_account=imports.NewAccountRequest("savings", "Test account"), expected_rows_new=p.rows))
        assert (first.rows, first.rows_new, first.rows_duplicate, first.counts_changed) == (p.rows, p.rows, 0, False)
        assert first.balance_check == "pass" and not first.breaks_accepted
        assert len(transactions.list_transactions(conn, first.account_id)) == p.rows
        stored = tmp_path / "uploads" / hashlib.sha256(data).hexdigest()
        assert stored.read_bytes() == data

        again = imports.commit(conn, imports.CommitRequest(p.token, account_id=first.account_id))
        assert (again.rows_new, again.rows_duplicate, again.file_stored) == (0, p.rows, False)
        assert len(transactions.list_transactions(conn, first.account_id)) == p.rows

        # the account the commit created is the one the next preview matches, when the file prints a number
        if p.account_no_masked is not None:
            nxt = preview.preview_file(conn, path.name, data, None, None)
            assert (nxt.account.status, nxt.account.account_id) == ("matched", first.account_id)
        golden = DATA / "golden" / f"{Path(name).stem}.json"
        if golden.exists():
            assert len(json.loads(golden.read_text(encoding="utf-8"))["rows"]) == p.rows
        assert len(accounts.list_accounts(conn)) in (1, 2)  # the account, plus the SBI MOD deposit
    finally:
        conn.close()
