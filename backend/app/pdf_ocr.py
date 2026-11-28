"""Recover positioned PDF text with LiteParse and locally installed OCR models."""

import os
import sys
from collections.abc import Callable
from pathlib import Path

from . import config, pdf_layout, sheets
from .parsers import PasswordRequired, TooManyPages


def read_statement(data: bytes, password: str | None, max_pages: int | None,
                   progress: Callable[[int, int], None] | None) -> sheets.Statement | None:
    from liteparse import models
    from liteparse.parser import LiteParse
    from liteparse.types import ParseError

    choice = config.PDF_OCR_BACKEND
    tessdata = Path(os.environ.get("TESSDATA_PREFIX") or Path(sys.prefix) / "share" / "tessdata")
    backends: list[str | None] = []
    if choice != "tesseract" and any(model.name == "ocria-nano" and model.complete for model in models.list()):
        backends.append("ocria-nano")
    if choice != "ocria-nano" and (tessdata / "eng.traineddata").is_file():
        backends.append("tesseract")
    # PDFium can still recover a PDF's text layer without installed OCR data.
    if not backends:
        backends.append(None)

    limit = config.MAX_PDF_PAGES if max_pages is None else max_pages
    for backend in backends:
        pages: list[list[pdf_layout.Word]] = []
        total = 0
        try:
            parser = LiteParse(
                ocr_enabled=backend is not None, ocr_backend=backend or "tesseract", emit_word_boxes=True,
                tessdata_path=str(tessdata) if backend == "tesseract" else None,
                dpi=250 if backend == "tesseract" else None,
                max_pages=max(1, limit), password=password, num_workers=2, quiet=True,
            )
            for batch in parser.parse_batches(data, batch_size=8):
                total = batch.total_pages
                if total > limit:
                    raise TooManyPages(total, limit)
                if batch.result.page_errors:
                    break
                for page in batch.result.pages:
                    pages.append([
                        pdf_layout.Word(word.text, word.x, word.x + word.width, word.y,
                                        item.font_size or word.height)
                        for item in page.text_items for word in item.words or [item] if word.text.strip()
                    ])
                    if progress is not None:
                        progress(len(pages), total)
        except ParseError as e:
            if str(e) == "PDF error: password required":
                raise PasswordRequired("PDF is password protected or password is wrong") from None
            continue

        if pages and len(pages) == total:
            statement = pdf_layout.read_statement(pages)
            if statement is not None and statement.rows:
                return statement
    return None
