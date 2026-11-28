"""Scanned PDFs use local OCR and return a checked preview or a specific error. Invented data."""

import os
import sys
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from liteparse import models
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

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


@pytest.mark.parametrize("backend", ["ocria-nano", "tesseract"])
def test_a_scanned_statement_reaches_the_checked_preview(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, backend: str,
) -> None:
    if backend == "ocria-nano":
        if not any(model.name == backend and model.complete for model in models.list()):
            pytest.skip("OCRia-nano-1 is not installed")
    else:
        tessdata = Path(os.environ.get("TESSDATA_PREFIX") or Path(sys.prefix) / "share" / "tessdata")
        if not (tessdata / "eng.traineddata").is_file():
            pytest.skip("Tesseract English language data is not installed")

    monkeypatch.setattr(config, "PARSE_ISOLATED", True)
    monkeypatch.setenv("FINTRACK_PDF_OCR_BACKEND", backend)
    image = Image.new("RGB", (1440, 680), "white")
    pen = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=27)
    rows = [
        ["HDFC BANK LIMITED"],
        ["Date", "Narration", "Debit", "Credit", "Balance"],
        ["01/07/2026", "Groceries", "125.00", "0.00", "875.00"],
        ["02/07/2026", "Salary", "0.00", "500.00", "1375.00"],
    ]
    for line, row in enumerate(rows):
        for x, word in zip((70, 350, 805, 995, 1170), row):
            pen.text((x, 40 + 70 * line), word, fill="black", font=font)
    buffer = BytesIO()
    pdf = Canvas(buffer, pagesize=(720, 340))
    pdf.drawImage(ImageReader(image), 0, 0, width=720, height=340)
    pdf.save()

    result = upload(client, buffer.getvalue())
    assert result.status_code == 200, result.text
    body = result.json()
    assert (body["bank"], body["rows"], body["balance"]["status"]) == ("HDFC", 2, "pass")
    assert body["totals"]["debit_paise"] == 12500
    assert body["totals"]["credit_paise"] == 50000
    assert body["totals"]["closing_paise"] == 137500
