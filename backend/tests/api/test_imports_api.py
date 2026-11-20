"""/api/imports/preview: upload one statement, read the checked preview, nothing is written.
All data is invented."""

import hashlib
import sqlite3
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config
from app.repo import accounts, parties
from app.services import preview
from tests.api.conftest import BASE, PASSWORD
from tests.fixtures import statements as s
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


def test_the_preview_carries_the_layout_warning(client: TestClient, fx: dict[str, bytes]) -> None:
    data = fx["hdfc.csv"].replace(b"Withdrawal Amt.", b"Debit Amount")
    r = client.post("/api/imports/preview", files={"file": ("hdfc.csv", data)})
    assert r.status_code == 200 and r.json()["layout_changed"] == "HDFC"
    assert upload(client, fx).json()["layout_changed"] is None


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


def session_of(client: TestClient) -> str:
    return hashlib.sha256(client.cookies[config.SESSION_COOKIE].encode()).hexdigest()


def second_browser(client: TestClient) -> TestClient:
    other = TestClient(client.app, base_url=BASE)
    assert other.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    return other


def test_another_browsers_logout_keeps_my_preview(client: TestClient, fx: dict[str, bytes]) -> None:
    token = upload(client, fx).json()["token"]
    assert second_browser(client).post("/api/auth/logout").status_code == 204
    assert client.get(f"/api/imports/preview/{token}").status_code == 200
    assert client.get(f"/api/imports/preview/{token}/rows").status_code == 200


def test_a_logout_forgets_only_that_sessions_previews(client: TestClient, fx: dict[str, bytes]) -> None:
    other = second_browser(client)
    mine = upload(client, fx).json()["token"]
    theirs = upload(other, fx).json()["token"]
    theirs_owner = session_of(other)
    assert other.post("/api/auth/logout").status_code == 204
    assert preview.held(mine, session_of(client))
    with pytest.raises(preview.PreviewExpired):
        preview.held(theirs, theirs_owner)


def test_changing_the_password_forgets_the_previews_of_the_sessions_it_ends(client: TestClient,
                                                                            fx: dict[str, bytes]) -> None:
    other = second_browser(client)
    mine = upload(client, fx).json()["token"]
    theirs = upload(other, fx).json()["token"]
    theirs_owner = session_of(other)
    r = client.post("/api/auth/password", json={"current": PASSWORD, "new": "another-pass-phrase"})
    assert r.status_code == 204
    assert preview.held(mine, session_of(client))
    with pytest.raises(preview.PreviewExpired):
        preview.held(theirs, theirs_owner)


def test_a_failed_password_change_keeps_every_preview(client: TestClient, fx: dict[str, bytes]) -> None:
    other = second_browser(client)
    theirs = upload(other, fx).json()["token"]
    r = client.post("/api/auth/password", json={"current": "not-the-password", "new": "another-pass-phrase"})
    assert r.status_code == 403
    assert preview.held(theirs, session_of(other))


def test_another_session_cannot_read_or_commit_my_preview(client: TestClient, fx: dict[str, bytes]) -> None:
    token = upload(client, fx).json()["token"]
    other = second_browser(client)
    for r in (other.get(f"/api/imports/preview/{token}"), other.get(f"/api/imports/preview/{token}/rows"),
              other.post("/api/imports/commit", json={"token": token, "new_account": {"kind": "savings", "name": "X"}})):
        assert r.status_code == 410 and error(r)["code"] == "preview_expired"  # as for a token that never existed
    assert client.get(f"/api/imports/preview/{token}").status_code == 200


def test_a_held_preview_carries_the_session_that_made_it(client: TestClient, fx: dict[str, bytes]) -> None:
    token = upload(client, fx).json()["token"]
    assert preview.held(token, session_of(client)).owner == session_of(client)


def test_the_preview_routes_need_a_session(anon: TestClient, fx: dict[str, bytes]) -> None:
    assert upload(anon, fx).status_code == 401
    assert anon.get("/api/imports/preview/x").status_code == 401
    assert anon.get("/api/imports/preview/x/rows").status_code == 401


@pytest.fixture
def uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(config, "UPLOADS_DIR", tmp_path / "uploads")
    return tmp_path / "uploads"


def commit(client: TestClient, token: str, **body: Any) -> Any:
    return client.post("/api/imports/commit", json={"token": token, **body})


def test_commit_returns_the_real_counts(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                        uploads: Path) -> None:
    acc = accounts.create_account(db, parties.get_self_party(db).id, "savings", "Test", "HDFC", "XXXXXXXXXX0001").id
    p = upload(client, fx).json()
    r = commit(client, p["token"], account_id=acc, expected_rows_new=p["rows_new"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["account_id"], body["account_created"], body["rows_new"], body["rows_duplicate"],
            body["counts_changed"]) == (acc, False, p["rows"], 0, False)
    assert all(isinstance(body[k], int) for k in ("import_id", "rows", "rows_new", "rows_duplicate"))
    assert body["steps"] in ("done", "running", "failed")
    assert [f.name for f in uploads.iterdir()] == [p["file_hash"]]
    second = upload(client, fx).json()
    again = commit(client, second["token"], account_id=acc, expected_rows_new=p["rows_new"]).json()
    assert (again["rows_new"], again["rows_duplicate"], again["counts_changed"]) == (0, p["rows"], True)


def test_commit_can_create_the_proposed_account(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                                uploads: Path) -> None:
    p = upload(client, fx).json()
    prop = p["account"]["proposal"]
    r = commit(client, p["token"], new_account={"kind": prop["kind"], "name": prop["name"]})
    assert r.status_code == 200 and r.json()["account_created"] is True
    assert accounts.get_account(db, r.json()["account_id"]) is not None


@pytest.mark.parametrize("body, status, code", [
    ({}, 400, "account_required"),
    ({"account_id": 999}, 404, "account_not_found"),
    ({"new_account": {"kind": "savings", "name": " "}}, 400, "invalid_account"),
    ({"account_id": 1, "bank": "Nowhere Bank"}, 400, "unknown_bank"),
])
def test_commit_refusals_have_a_code(client: TestClient, fx: dict[str, bytes], uploads: Path,
                                     body: dict[str, Any], status: int, code: str) -> None:
    token = upload(client, fx).json()["token"]
    r = commit(client, token, **body)
    assert (r.status_code, error(r)["code"]) == (status, code)
    assert not uploads.exists()


def test_commit_refuses_a_mismatched_account(client: TestClient, db: sqlite3.Connection, fx: dict[str, bytes],
                                             uploads: Path) -> None:
    other = accounts.create_account(db, parties.get_self_party(db).id, "savings", "Other", "HDFC", "XXXXXXXXXX0002").id
    token = upload(client, fx).json()["token"]
    r = commit(client, token, account_id=other)
    assert (r.status_code, error(r)["code"]) == (409, "account_number_mismatch")


def test_commit_of_an_unknown_token_is_a_410(client: TestClient, uploads: Path) -> None:
    r = commit(client, "not-a-token", account_id=1)
    assert r.status_code == 410 and error(r)["code"] == "preview_expired"


def test_commit_checks_its_body(client: TestClient) -> None:
    assert client.post("/api/imports/commit", json={}).status_code == 422
    assert commit(client, "t", expected_rows_new=-1).status_code == 422
    assert commit(client, "t", new_account={"kind": "savings"}).status_code == 422


def test_a_failed_balance_check_needs_accept_breaks(client: TestClient, db: sqlite3.Connection, uploads: Path) -> None:
    rows = s.hdfc_rows()
    rows[3] = replace(rows[3], bal=rows[3].bal + 100)
    p = client.post("/api/imports/preview", files={"file": ("x.xlsx", s.hdfc_statement_xlsx(rows))}).json()
    assert p["balance"]["status"] == "fail"
    acc = accounts.create_account(db, parties.get_self_party(db).id, "savings", "Test", "HDFC", "XXXXXXXXXX0001").id
    r = commit(client, p["token"], account_id=acc)
    assert (r.status_code, error(r)["code"]) == (409, "balance_check_failed")
    ok = commit(client, p["token"], account_id=acc, accept_breaks=True)
    assert ok.status_code == 200 and ok.json()["breaks_accepted"] is True


def test_commit_needs_a_session(anon: TestClient) -> None:
    assert anon.post("/api/imports/commit", json={"token": "x", "account_id": 1}).status_code == 401
