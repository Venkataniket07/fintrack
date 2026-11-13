"""A PDF with no text at all is a photo or a scan: the user is told that, not that "no transactions were found".
Invented data."""

import io
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import config, parsers
from tests.fixtures.statements import _canvas


def picture_only_pdf(pages: int = 2) -> bytes:
    """Pages that hold a drawn box and nothing a reader could select, which is what a scanner leaves."""
    buf, c = _canvas(None)
    for _ in range(pages):
        c.rect(50, 50, 400, 600, stroke=1, fill=0)
        c.showPage()
    c.save()
    return buf.getvalue()


def upload(client: TestClient, data: bytes, **form: str) -> Any:
    return client.post("/api/imports/preview", files={"file": ("scan.pdf", data)}, data=form)


def test_the_parser_names_a_pdf_with_no_text() -> None:
    with pytest.raises(parsers.NoText):
        parsers.parse_pdf(picture_only_pdf())


def test_a_pdf_with_text_is_not_called_scanned(fx: dict[str, bytes]) -> None:
    df, _ = parsers.parse_pdf(fx["hdfc.pdf"])
    assert len(df) > 0


def test_the_user_is_told_it_looks_scanned(client: TestClient) -> None:
    r = upload(client, picture_only_pdf())
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "no_text"
    assert "scanned" in detail["message"] and "no text" in detail["message"]



def test_it_is_still_named_when_read_in_the_child(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "PARSE_ISOLATED", True)
    r = upload(client, picture_only_pdf())
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "no_text")
