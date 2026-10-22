"""/api/imports/preview (task 5.3): upload one statement, read the checked preview, nothing is written.
All data is invented."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config
from app.repo import accounts, parties
from app.services import preview
from tests.fixtures.make import PW

UPLOADS = Path(__file__).resolve().parents[3] / "uploads"
CSV_NO_BANK = b"Date,Narration,Withdrawal Amt.,Deposit Amt.,Closing Balance\n01/07/2026,TEST PAYMENT ONE,100.00,,900.00\n"


@pytest.fixture(autouse=True)
def clean_store() -> None:
    preview.forget_all()


def upload(client: TestClient, fx: dict[str, bytes], name: str = "hdfc_statement.xlsx", **form: str) -> Any:
    return client.post("/api/imports/preview", files={"file": (name, fx[name])}, data=form)


def error(r: Any) -> dict[str, str]:
    assert isinstance(r.json()["detail"], dict), r.text
    return r.json()["detail"]


def test_preview_returns_the_checked_statement(client: TestClient, fx: dict[str, bytes]) -> None:
    r = upload(client, fx)
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["file_name"], p["file_type"], p["bank"], p["bank_source"], p["bank_confidence"]) == (
        "hdfc_statement.xlsx", "xlsx", "HDFC", "detected", 90)
    assert p["token"] and p["balance"]["status"] == "pass" and p["balance"]["breaks"] == []
    assert p["account"]["status"] == "proposed" and p["account"]["proposal"]["kind"] == "savings"
    assert p["rows_new"] == p["rows"] and p["rows_duplicate"] == 0
    assert p["totals"]["opening_paise"] is not None and p["footer"]["closing"] == p["totals"]["closing_paise"]
    assert p["already_imported"] is None and p["deposit"] is None
    assert all(isinstance(p["totals"][k], int) for k in ("debit_paise", "credit_paise"))  # paise, never rupee floats


def test_a_matched_account_is_returned(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    acc = accounts.create_account(db, parties.get_self_party(db).id, "savings", "Test", "HDFC", "XXXXXXXXXX0001").id
    p = upload(client, fx).json()
    assert (p["account"]["status"], p["account"]["account_id"]) == ("matched", acc)


def test_the_bank_can_be_overridden_on_upload_and_later(client: TestClient, fx: dict[str, bytes]) -> None:
    p = upload(client, fx, bank="sbi").json()
    assert (p["bank"], p["bank_source"], p["bank_confidence"]) == ("SBI", "user", None)
    again = client.get(f"/api/imports/preview/{p['token']}")
    assert again.status_code == 200 and again.json()["bank"] == "HDFC"
    other = client.get(f"/api/imports/preview/{p['token']}", params={"bank": "Indian Bank"})
    assert other.json()["bank"] == "Indian Bank"


def test_an_unknown_bank_is_a_400(client: TestClient, fx: dict[str, bytes]) -> None:
    r = upload(client, fx, bank="Nowhere Bank")
    assert r.status_code == 400 and error(r)["code"] == "unknown_bank"


def test_a_pdf_with_a_password(client: TestClient, fx: dict[str, bytes]) -> None:
    r = upload(client, fx, "hdfc_locked.pdf")
    assert r.status_code == 422 and error(r)["code"] == "password_required"
    r = upload(client, fx, "hdfc_locked.pdf", password="not-the-password")
    assert r.status_code == 422 and error(r)["code"] == "password_required"
    r = upload(client, fx, "hdfc_locked.pdf", password=PW)
    assert r.status_code == 200 and r.json()["file_type"] == "pdf"
    assert PW not in r.text


def test_the_password_is_not_echoed_when_the_request_is_invalid(client: TestClient, fx: dict[str, bytes]) -> None:
    r = client.post("/api/imports/preview", data={"password": PW})  # no file
    assert r.status_code == 422 and PW not in r.text


def test_one_file_per_request(client: TestClient, fx: dict[str, bytes]) -> None:
    r = client.post("/api/imports/preview", files=[("file", ("a.xlsx", fx["hdfc_statement.xlsx"])),
                                                   ("file", ("b.xlsx", fx["hdfc_statement.xlsx"]))])
    assert r.status_code == 400 and error(r)["code"] == "one_file"
    assert client.post("/api/imports/preview", files=[]).status_code == 422


def test_an_oversize_file_is_a_413(client: TestClient, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 1000)
    r = upload(client, fx)
    assert r.status_code == 413 and error(r)["code"] == "file_too_large"


def test_other_limits_and_unreadable_files(client: TestClient, fx: dict[str, bytes], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MAX_PDF_PAGES", 1)
    assert (upload(client, fx, "hdfc.pdf").status_code, error(upload(client, fx, "hdfc.pdf"))["code"]) == (413, "too_many_pages")
    monkeypatch.setattr(config, "MAX_IMPORT_ROWS", 3)
    assert error(upload(client, fx))["code"] == "too_many_rows"
    r = client.post("/api/imports/preview", files={"file": ("x.png", b"\x89PNG\r\n\x1a\n\x00\x00")})
    assert r.status_code == 415 and error(r)["code"] == "unsupported_file"
    r = client.post("/api/imports/preview", files={"file": ("x.xlsx", b"PK\x03\x04 broken")})
    assert r.status_code == 422 and error(r)["code"] == "unreadable"


def test_a_csv_without_a_bank_asks_for_one(client: TestClient) -> None:
    p = client.post("/api/imports/preview", files={"file": ("x.csv", CSV_NO_BANK)}).json()
    assert p["bank"] is None and p["account"]["status"] == "needs_bank"


def test_an_unknown_or_expired_token_is_a_410(client: TestClient, fx: dict[str, bytes]) -> None:
    r = client.get("/api/imports/preview/not-a-token")
    assert r.status_code == 410 and error(r)["code"] == "preview_expired"
    token = upload(client, fx).json()["token"]
    preview.forget_all()
    assert client.get(f"/api/imports/preview/{token}").status_code == 410


def test_rows_endpoint_pages_and_filters(client: TestClient, fx: dict[str, bytes]) -> None:
    p = upload(client, fx).json()
    r = client.get(f"/api/imports/preview/{p['token']}/rows", params={"offset": 2, "limit": 3})
    assert r.status_code == 200
    page = r.json()
    assert page["total"] == p["rows"] and [x["file_row"] for x in page["rows"]] == [3, 4, 5]
    assert set(page["rows"][0]) == {"file_row", "txn_date", "direction", "amount_paise", "balance_paise",
                                    "narration", "ref_no", "flags"}
    assert isinstance(page["rows"][0]["amount_paise"], int)
    flagged = client.get(f"/api/imports/preview/{p['token']}/rows", params={"flagged": "true"}).json()
    assert flagged == {"total": 0, "rows": []}  # a clean statement has no flagged rows


@pytest.mark.parametrize("params", [{"offset": -1}, {"limit": 0}, {"limit": 501}])
def test_rows_endpoint_refuses_bad_paging(client: TestClient, fx: dict[str, bytes], params: dict[str, int]) -> None:
    token = upload(client, fx).json()["token"]
    assert client.get(f"/api/imports/preview/{token}/rows", params=params).status_code == 422


def test_rows_of_an_unknown_token_is_a_410(client: TestClient) -> None:
    r = client.get("/api/imports/preview/not-a-token/rows")
    assert r.status_code == 410 and error(r)["code"] == "preview_expired"


def test_preview_writes_nothing(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes]) -> None:
    before = list(db.iterdump())
    before_files = sorted(UPLOADS.rglob("*")) if UPLOADS.exists() else None
    upload(client, fx)
    upload(client, fx, "hdfc.pdf")
    assert list(db.iterdump()) == before
    assert (sorted(UPLOADS.rglob("*")) if UPLOADS.exists() else None) == before_files


def test_logout_clears_the_held_previews(client: TestClient, fx: dict[str, bytes]) -> None:
    token = upload(client, fx).json()["token"]
    assert client.post("/api/auth/logout").status_code == 204
    with pytest.raises(preview.PreviewExpired):
        preview.held(token)


def test_the_preview_routes_need_a_session(anon: TestClient, fx: dict[str, bytes]) -> None:
    assert upload(anon, fx).status_code == 401
    assert anon.get("/api/imports/preview/x").status_code == 401
    assert anon.get("/api/imports/preview/x/rows").status_code == 401
