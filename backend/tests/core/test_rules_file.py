"""The safe loader for hand-edited rules files: the rules, or the problem with its line. Invented data."""

from pathlib import Path

import pytest

from app.categorize import CATEGORIES_FILE, Categories, load_categories, read_categories
from app.rules_file import FileProblem, RulesFileError, read_rules

GOOD = """categories:
  - {key: food, label: Food, kind: expense, keywords: [swiggy]}
  - {key: salary, label: Salary, kind: income, keywords: [payroll]}
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "categories.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_a_good_file_loads_as_before(tmp_path: Path) -> None:
    got = read_categories(write(tmp_path, GOOD))
    assert isinstance(got, Categories) and got == load_categories(write(tmp_path, GOOD))


def test_the_shipped_file_loads() -> None:
    assert isinstance(read_categories(CATEGORIES_FILE), Categories)


def test_a_bad_entry_names_its_line_and_reason(tmp_path: Path) -> None:
    text = GOOD + "  - {key: dining, label: Dining, kind: spend, keywords: [zomato]}\n"
    got = read_categories(write(tmp_path, text))
    assert isinstance(got, FileProblem)
    assert got == FileProblem("categories.yaml", "category 3 'dining': unknown kind 'spend' (use income, expense, transfer, investment)", 4)
    assert got.text() == ("categories.yaml has a problem on line 4: category 3 'dining': "
                          "unknown kind 'spend' (use income, expense, transfer, investment)")


def test_a_yaml_syntax_error_names_its_line(tmp_path: Path) -> None:
    got = read_categories(write(tmp_path, "categories:\n  - {key: food, label: Food\n  - {key: x}\n"))
    assert isinstance(got, FileProblem) and got.line is not None and got.line >= 2
    assert "not valid YAML" in got.detail


def test_a_problem_with_no_line_says_so_without_one(tmp_path: Path) -> None:
    got = read_categories(write(tmp_path, "categories: []\n"))
    assert isinstance(got, FileProblem)
    assert got == FileProblem("categories.yaml", "no categories", None)
    assert got.text() == "categories.yaml has a problem: no categories"


def test_a_missing_file_is_a_problem(tmp_path: Path) -> None:
    got = read_categories(tmp_path / "categories.yaml")
    assert got == FileProblem("categories.yaml", "file not found", None)


def test_a_file_that_is_not_text_is_a_problem(tmp_path: Path) -> None:
    path = tmp_path / "categories.yaml"
    path.write_bytes(b"categories:\n  - \xff\xfe\x00\n")
    got = read_categories(path)
    assert isinstance(got, FileProblem) and "UTF-8" in got.detail


def test_an_unexpected_failure_in_a_parser_is_still_a_problem(tmp_path: Path) -> None:
    def parse(text: str, source: str) -> str:
        raise KeyError("boom")

    got = read_rules(write(tmp_path, GOOD), parse)
    assert isinstance(got, FileProblem) and got.source == "categories.yaml" and "KeyError" in got.detail


def test_any_rules_file_can_raise_its_own_line(tmp_path: Path) -> None:
    def parse(text: str, source: str) -> str:
        raise RulesFileError(source, "pattern 'ab' needs at least 4 letters", 7)

    got = read_rules(write(tmp_path, "x"), parse)
    assert got == FileProblem("categories.yaml", "pattern 'ab' needs at least 4 letters", 7)


@pytest.mark.parametrize("text", [GOOD, "categories: []\n"])
def test_load_categories_still_raises_on_a_bad_file(tmp_path: Path, text: str) -> None:
    path = write(tmp_path, text)
    if text == GOOD:
        assert load_categories(path)
    else:
        with pytest.raises(ValueError, match="categories.yaml: no categories"):
            load_categories(path)
