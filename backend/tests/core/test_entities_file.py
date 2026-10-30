"""backend/entities.yaml: loaded through the safe loader, checked entry by entry, never able to stop the app.
All data is invented."""

import logging
from pathlib import Path

import pytest

from app import entities
from app.entities import ENTITIES_FILE, Entities, Entity, read_entities
from app.rules_file import FileProblem

GOOD = """entities:
  - key: shopone
    name: Shop One
    type: merchant
    vpa_patterns: [shopone*, shop.one*]
    keywords: [shop one]
    aliases: [shop one private limited]
  - key: testexam
    name: Test Exam Board
    type: exam_body
    vpa_patterns: [testexam*]
"""


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "entities.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def entry(**fields: str) -> str:
    base = {"key": "shoptwo", "name": "Shop Two", "type": "merchant", **fields}
    return "entities:\n  - {" + ", ".join(f"{k}: {v}" for k, v in base.items()) + "}\n"


def test_a_good_file_loads_every_field(tmp_path: Path) -> None:
    got = read_entities(write(tmp_path, GOOD))
    assert got == Entities((
        Entity("shopone", "Shop One", "merchant", ("shopone*", "shop.one*"), ("shop one",), ("shop one private limited",)),
        Entity("testexam", "Test Exam Board", "exam_body", ("testexam*",), (), ())))


def test_the_shipped_file_loads() -> None:
    got = read_entities(ENTITIES_FILE)
    assert isinstance(got, Entities) and got.items
    assert len({e.key for e in got.items}) == len(got.items)


@pytest.mark.parametrize("pattern", ["abc*", "a*b*c", "*xyz", "12345*", "ab"])
def test_a_pattern_with_fewer_than_four_letters_is_refused(tmp_path: Path, pattern: str) -> None:
    got = read_entities(write(tmp_path, entry(vpa_patterns=f"['{pattern}']")))
    assert isinstance(got, FileProblem) and got.line == 2
    assert "at least 4 letters" in got.detail and f"'{pattern}'" in got.detail


def test_a_pattern_of_exactly_four_letters_is_accepted(tmp_path: Path) -> None:
    assert isinstance(read_entities(write(tmp_path, entry(vpa_patterns="['abcd*']"))), Entities)


@pytest.mark.parametrize("pattern", ["shop@bank", "shop two*", "shop/two*", "shop?two"])
def test_a_pattern_is_only_the_part_before_the_at_sign_and_only_simple_wildcards(tmp_path: Path, pattern: str) -> None:
    got = read_entities(write(tmp_path, entry(vpa_patterns=f"['{pattern}']")))
    assert isinstance(got, FileProblem) and "pattern" in got.detail


def test_a_pattern_is_lower_cased(tmp_path: Path) -> None:
    got = read_entities(write(tmp_path, entry(vpa_patterns="['ShopTwo*']")))
    assert isinstance(got, Entities) and got.items[0].vpa_patterns == ("shoptwo*",)


@pytest.mark.parametrize("fields, detail", [
    ({"type": "shop"}, "unknown type 'shop' (use merchant, institution, exam_body)"),
    ({"key": "Shop-Two"}, "key must be lower-case letters, digits and _"),
    ({"name": "'  '"}, "name must not be blank"),
    ({"colour": "red"}, "unknown field 'colour'"),
    ({"keywords": "[]"}, "keywords must not be empty"),
    ({"aliases": "shop"}, "aliases must be a list"),
    ({"keywords": "['...']"}, "keyword 1 has no letters or digits"),
])
def test_a_bad_entry_names_its_line_and_reason(tmp_path: Path, fields: dict[str, str], detail: str) -> None:
    got = read_entities(write(tmp_path, entry(**fields)))
    assert isinstance(got, FileProblem) and got.line == 2 and detail in got.detail


def test_the_problem_names_the_entry(tmp_path: Path) -> None:
    got = read_entities(write(tmp_path, GOOD + "  - {key: bad, name: Bad, type: shop}\n"))
    assert got == FileProblem("entities.yaml", "business 3 'bad': unknown type 'shop' (use merchant, institution, exam_body)", 12)
    assert isinstance(got, FileProblem) and got.text().startswith("entities.yaml has a problem on line 12: business 3 'bad'")


def test_a_duplicate_key_is_refused(tmp_path: Path) -> None:
    got = read_entities(write(tmp_path, GOOD + "  - {key: shopone, name: Other, type: merchant}\n"))
    assert isinstance(got, FileProblem) and "duplicate key" in got.detail and got.line == 12


@pytest.mark.parametrize("field, value", [("vpa_patterns", "[shopone*]"), ("keywords", "[shop one]"),
                                          ("aliases", "[shop one private limited]")])
def test_a_term_may_belong_to_one_business_only(tmp_path: Path, field: str, value: str) -> None:
    got = read_entities(write(tmp_path, GOOD + "  - {key: rival, name: Rival, type: merchant, " + field + ": " + value + "}\n"))
    assert isinstance(got, FileProblem) and "already in 'shopone'" in got.detail


def test_a_yaml_syntax_error_names_its_line(tmp_path: Path) -> None:
    got = read_entities(write(tmp_path, "entities:\n  - {key: shopone, name: Shop One\n  - {key: x}\n"))
    assert isinstance(got, FileProblem) and got.line is not None and got.line >= 2 and "not valid YAML" in got.detail


@pytest.mark.parametrize("text, detail", [("entities: []\n", "no businesses"), ("shops: []\n", "unknown top-level field 'shops'"),
                                          ("- just\n- a list\n", "expected 'entities:' at the top"),
                                          ("entities: shop\n", "entities must be a list")])
def test_a_problem_with_the_file_as_a_whole_has_no_line(tmp_path: Path, text: str, detail: str) -> None:
    assert read_entities(write(tmp_path, text)) == FileProblem("entities.yaml", detail, None)


def test_an_unsafe_yaml_tag_is_refused_not_run(tmp_path: Path) -> None:
    got = read_entities(write(tmp_path, "entities: !!python/object/apply:os.getcwd []\n"))
    assert isinstance(got, FileProblem)


def test_a_missing_or_unreadable_file_is_a_problem(tmp_path: Path) -> None:
    assert read_entities(tmp_path / "entities.yaml") == FileProblem("entities.yaml", "file not found", None)
    path = tmp_path / "entities.yaml"
    path.write_bytes(b"entities:\n  - \xff\xfe\x00\n")
    got = read_entities(path)
    assert isinstance(got, FileProblem) and "UTF-8" in got.detail


@pytest.fixture
def fresh(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "entities.yaml"
    monkeypatch.setattr(entities, "ENTITIES_FILE", path)
    monkeypatch.setattr(entities, "_active", None)
    monkeypatch.setattr(entities, "_problem", None)
    return path


def test_a_broken_file_gives_no_businesses_and_a_problem_never_an_error(
        fresh: Path, caplog: pytest.LogCaptureFixture) -> None:
    fresh.write_text(GOOD + "  - {key: bad, name: Bad, type: shop}\n", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        assert entities.active_entities() == Entities(())
    problem = entities.entities_problem()
    assert problem is not None and problem.line == 12
    assert "entities.yaml has a problem on line 12" in caplog.text


def test_a_missing_file_is_set_aside_the_same_way(fresh: Path) -> None:
    assert entities.active_entities() == Entities(())
    assert entities.entities_problem() == FileProblem("entities.yaml", "file not found", None)


def test_a_good_file_is_in_force_with_no_problem(fresh: Path) -> None:
    fresh.write_text(GOOD, encoding="utf-8")
    assert [e.key for e in entities.active_entities().items] == ["shopone", "testexam"]
    assert entities.entities_problem() is None
