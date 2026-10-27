"""The load-test command (task 13.4) at a tiny size: the generated data is sound, nothing outside its folder is
touched, and every measurement is made. The 500,000-row run is by hand (see plan/phases/13-hardening.md)."""

from pathlib import Path

import pytest

from app import config
from app.services import imports
from app.tools import load_test

HOOKS_BEFORE = list(imports.POST_IMPORT_HOOKS)


def test_each_account_gets_exactly_the_rows_asked_for_in_date_order() -> None:
    data = load_test.synthetic(3, 200)
    assert [len(r) for r in data] == [200, 200, 200]
    for lines in data:
        assert [ln.day for ln in lines] == sorted(ln.day for ln in lines)
        assert all((ln.debit > 0) != (ln.credit > 0) for ln in lines)  # one side only, in whole paise
        assert all(type(ln.debit) is int and type(ln.credit) is int for ln in lines)


def test_the_same_seed_gives_the_same_lines() -> None:
    assert load_test.synthetic(2, 100, seed=3) == load_test.synthetic(2, 100, seed=3)
    assert load_test.synthetic(2, 100, seed=3) != load_test.synthetic(2, 100, seed=4)


def test_an_own_transfer_is_a_debit_in_one_account_and_the_same_credit_in_another() -> None:
    data = load_test.synthetic(2, 400)
    debits = {(ln.day, ln.debit) for ln in data[0] if "SELF TRANSFER" in ln.narration and ln.debit}
    credits = {(ln.day, ln.credit) for ln in data[1] if "SELF TRANSFER" in ln.narration and ln.credit}
    assert debits & credits


def test_a_run_imports_every_row_measures_every_read_and_leaves_the_real_folders_alone(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    uploads = tmp_path / "real_uploads"
    monkeypatch.setattr(config, "UPLOADS_DIR", uploads)
    work = tmp_path / "work"
    messages: list[str] = []

    report = load_test.run(2, 300, work, export=True, load=True, log=messages.append)

    assert report.rows == 600 and [t.rows for t in report.imports] == [300, 300]
    assert all(t.preview > 0 and t.commit > 0 and set(t.hooks) == {"counterparties", "transfers", "recurring"}
               for t in report.imports)
    labels = {t.label for t in report.reads}
    assert {"first page, all accounts", "People & payees", "Recurring", "JSON export"} <= labels
    assert any(label.startswith("dashboard summary") for label in labels)
    assert all(t.seconds >= 0 for t in report.reads)
    assert report.export_bytes and report.load_seconds is not None and report.load_peak_bytes
    assert len(messages) == 3  # the generated count and one line per import
    assert not uploads.exists()  # the stored statements went into the scratch folder
    assert (work / "uploads").is_dir() and config.UPLOADS_DIR == uploads  # and the setting is back
    assert imports.POST_IMPORT_HOOKS == HOOKS_BEFORE  # the app's own after-import steps are restored


def test_a_folder_that_exists_is_refused_so_nothing_is_overwritten(tmp_path: Path) -> None:
    with pytest.raises(FileExistsError):
        load_test.run(1, 10, tmp_path)


@pytest.mark.parametrize(("accounts", "rows"), [(0, 10), (1, 0), (1, config.MAX_IMPORT_ROWS + 1)])
def test_sizes_outside_the_limits_are_refused(tmp_path: Path, accounts: int, rows: int) -> None:
    with pytest.raises(ValueError):
        load_test.run(accounts, rows, tmp_path / "never")
    assert not (tmp_path / "never").exists()


def test_the_command_prints_the_timings_and_removes_its_folder(capsys: pytest.CaptureFixture[str],
                                                              monkeypatch: pytest.MonkeyPatch,
                                                              tmp_path: Path) -> None:
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    assert load_test.main(["--accounts", "1", "--rows", "50"]) == 0
    out = capsys.readouterr().out
    assert "50 rows" in out and "first page, all accounts" in out and "ms" in out
    assert list(tmp_path.iterdir()) == []
