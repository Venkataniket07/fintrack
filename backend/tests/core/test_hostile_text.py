"""Text a hostile file can hold, a megabyte of one shape, through every pattern that reads untrusted text.
Each must finish in well under a second; a pattern that backtracks quadratically takes hours."""

import re
import time

import pytest

from app import narration, parsers, pdf_layout

SIZE = 1_000_000
BUDGET = 5.0  # seconds; linear work on a megabyte takes 1 to 2, a quadratic pattern takes hours

SHAPES = {
    "digits": "1" * SIZE,
    "letters": "A" * SIZE,
    "handle_no_at": "A." * (SIZE // 2),
    "handle_then_at": "A" * SIZE + "@",
    "many_ats": "A@" * (SIZE // 2),
    "mask": "X" * SIZE,
    "mask_then_letter": "X" * SIZE + "Y",
    "dashes": "-" * SIZE,
    "slashes": "/" * SIZE,
    "dash_words": "AB-" * (SIZE // 3),
    "spaced_digits": "1 " * (SIZE // 2),
    "amount_text": "TXN AMT 1 " * (SIZE // 10),
    "ifsc": "ABCD0" * (SIZE // 5),
    "parens": "(" * SIZE,
    "open_parens": "(A" * (SIZE // 2),
    "opening_label": "Opening Bal " * (SIZE // 12),
    "opening_word": "Opening Balance" * (SIZE // 15),
    "amount_digits": "1," * (SIZE // 2),
    "amount_dots": "1." * (SIZE // 2),
}
PREFIXES = ["", "UPI-", "NEFT-", "IMPS-", "POS ", "POS-", "ACH D-", "ATW-", "DEP TFR   UPI/"]


def finishes_fast(fn) -> None:
    start = time.perf_counter()
    fn()
    assert time.perf_counter() - start < BUDGET


@pytest.mark.parametrize("prefix", PREFIXES)
@pytest.mark.parametrize("shape", SHAPES)
def test_narration_parse_is_linear(prefix: str, shape: str) -> None:
    text = prefix + SHAPES[shape]
    finishes_fast(lambda: narration.parse(text))


@pytest.mark.parametrize("shape", SHAPES)
def test_header_cleaning_is_linear(shape: str) -> None:
    text = SHAPES[shape]
    finishes_fast(lambda: parsers._clean_header(text))
    finishes_fast(lambda: parsers.map_columns([text, "Date", "Narration", "Debit"]))


@pytest.mark.parametrize("shape", SHAPES)
def test_opening_balance_line_is_linear(shape: str) -> None:
    text = "Opening Bal " + SHAPES[shape]
    finishes_fast(lambda: pdf_layout.OPENING.search(text))
    line = pdf_layout.Line(1, 0.0, [pdf_layout.Word(text, 0.0, 1.0, 0.0, 8.0)])
    finishes_fast(lambda: pdf_layout._opening([line]))


PATTERNS = [(f"{mod.__name__}.{name}", rx) for mod in (narration, pdf_layout)
            for name, rx in vars(mod).items() if isinstance(rx, re.Pattern)]


# Only ever applied with fullmatch to one word, where an open-ended digit run is read once; search or sub would
# rescan it from every start.
WHOLE_WORD_ONLY = {"app.pdf_layout.AMOUNT", "app.pdf_layout.FOOTER_AMOUNT"}


@pytest.mark.parametrize("shape", SHAPES)
@pytest.mark.parametrize("label,rx", PATTERNS, ids=[p[0] for p in PATTERNS])
def test_every_pattern_is_linear(label: str, rx: re.Pattern[str], shape: str) -> None:
    text = SHAPES[shape]
    finishes_fast(lambda: rx.fullmatch(text))
    if label not in WHOLE_WORD_ONLY:
        finishes_fast(lambda: rx.search(text))
        finishes_fast(lambda: rx.match(text))
        finishes_fast(lambda: rx.sub(" ", text))


def test_a_long_upi_handle_is_still_read() -> None:
    assert narration.parse("UPI-TEST PERSON ONE-person1@okaxis-UBIN0000001-428157026997-GIFT").vpa == "person1@okaxis"


def test_a_pos_narration_still_names_the_shop() -> None:
    assert narration.parse("POS 416021XXXXXX1234 TEST SHOP ONE").name == "Test Shop One"


def test_a_header_with_a_bracketed_note_is_still_matched() -> None:
    assert parsers._clean_header("Withdrawal Amt. (INR)") == "withdrawalamt"
