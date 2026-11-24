"""app.tools.rules_export: the active ruleset as a JSON file. All data is invented."""

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app import config
from app.repo.db import connect
from app.rules.ruleset import RuleSet
from app.tools import rules_export as tool
from tests.repo.conftest import add_account, add_txn
from tests.repo.rules_support import A, B, NARRATIONS, store


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    monkeypatch.setattr(config, "DB_URL", f"sqlite:///{(tmp_path / 'tool.db').as_posix()}")
    conn = connect()
    yield conn
    conn.close()


def test_it_writes_the_active_ruleset_and_says_so(db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    store(db, A)
    out = tmp_path / "rules.json"
    assert tool.main(["--out", str(out)]) == 0
    body = json.loads(out.read_text(encoding="utf-8"))
    assert (body["version"], body["state"]) == (1, "active") and len(body["checksum"]) == 64
    rs = RuleSet.model_validate({k: body[k] for k in ("categories", "rules", "refund_category")})
    assert rs.checksum() == body["checksum"]  # the file holds the whole ruleset, so it can be read back
    assert "Wrote ruleset v1" in capsys.readouterr().out


def test_it_holds_no_transaction(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, A)
    add_txn(db, add_account(db), narration=NARRATIONS["swiggy"].format(n=1))
    out = tmp_path / "rules.json"
    tool.main(["--out", str(out)])
    assert "428157" not in out.read_text(encoding="utf-8")


def test_it_exports_another_version_when_asked(db: sqlite3.Connection, tmp_path: Path) -> None:
    store(db, A)
    store(db, B)
    out = tmp_path / "v1.json"
    assert tool.main(["--out", str(out), "--version", "1"]) == 0
    body = json.loads(out.read_text(encoding="utf-8"))
    assert (body["version"], body["state"]) == (1, "retired")
    assert tool.main(["--out", str(tmp_path / "v9.json"), "--version", "9"]) == 1


def test_it_does_not_overwrite_a_file(db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    store(db, A)
    out = tmp_path / "rules.json"
    out.write_text("mine", encoding="utf-8")
    assert tool.main(["--out", str(out)]) == 1
    assert out.read_text(encoding="utf-8") == "mine" and "exists" in capsys.readouterr().out


def test_with_no_active_ruleset_nothing_is_written(db: sqlite3.Connection, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "rules.json"
    assert tool.main(["--out", str(out)]) == 1
    assert not out.exists() and "No ruleset is active" in capsys.readouterr().out


def test_a_missing_database_is_reported_not_created(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = tmp_path / "none.db"
    assert tool.main(["--out", str(tmp_path / "r.json"), "--db", str(missing)]) == 1
    assert "No database" in capsys.readouterr().out and not missing.exists()
