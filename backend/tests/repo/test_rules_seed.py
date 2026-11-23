"""services.rules_seed: categories.yaml as ruleset v1, once. All data is invented."""

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.categorize import load_categories, parse_categories
from app.narration import parse
from app.repo import rules as repo
from app.repo.db import connect
from app.rules.engine import compile_rules
from app.rules.facts import build_facts
from app.rules.legacy import ruleset_from_categories
from app.services import rules_seed
from tests.repo.conftest import add_account, add_txn

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "rules_parity"
FROZEN = FIXTURES / "categories.yaml"
CASES = json.loads((FIXTURES / "corpus.json").read_text(encoding="utf-8"))

SMALL = """\
categories:
  - key: food
    label: Food
    kind: expense
    keywords: [swiggy, pizza hut]
  - key: salary
    label: Salary
    kind: income
    keywords: [payroll]
  - key: refund
    label: Refund
    kind: income
refund_category: refund
"""


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = connect(str(tmp_path / "seed.db"))
    yield c
    c.close()


def write(tmp_path: Path, text: str, name: str = "cats.yaml") -> Path:
    p = tmp_path / name
    p.write_bytes(text.encode("utf-8"))
    return p


def test_the_first_import_makes_version_one_active_from_the_file(conn: sqlite3.Connection, tmp_path: Path) -> None:
    path = write(tmp_path, SMALL)
    got = rules_seed.import_categories(conn, path)
    assert (got.status, got.version) == ("created", 1)
    info = repo.active_info(conn)
    assert info is not None and info.id == got.ruleset_id
    assert (info.version, info.state, info.source, info.parent_version) == (1, "active", "seed", None)
    assert info.source_sha256 == hashlib.sha256(SMALL.encode()).hexdigest()
    assert (got.categories, got.rules) == (3, 2)


def test_the_stored_ruleset_is_what_the_translation_gives(conn: sqlite3.Connection, tmp_path: Path) -> None:
    got = rules_seed.import_categories(conn, write(tmp_path, SMALL))
    assert repo.load(conn, got.ruleset_id) == ruleset_from_categories(parse_categories(SMALL))


def test_a_second_run_changes_nothing(conn: sqlite3.Connection, tmp_path: Path) -> None:
    path = write(tmp_path, SMALL)
    first = rules_seed.import_categories(conn, path)
    again = rules_seed.import_categories(conn, path)
    assert (again.status, again.version, again.ruleset_id) == ("unchanged", 1, first.ruleset_id)
    assert [i.version for i in repo.list_infos(conn)] == [1]


def test_an_edit_that_does_not_change_the_rules_is_not_a_new_version(conn: sqlite3.Connection, tmp_path: Path) -> None:
    rules_seed.import_categories(conn, write(tmp_path, SMALL))
    reformatted = "# a comment\n" + SMALL.replace("[swiggy, pizza hut]", "[Swiggy, PIZZA  hut]")
    again = rules_seed.import_categories(conn, write(tmp_path, reformatted, "edited.yaml"))
    assert (again.status, again.version) == ("unchanged", 1)
    assert [i.version for i in repo.list_infos(conn)] == [1]


def test_a_changed_file_while_a_ruleset_is_active_becomes_a_draft_and_leaves_the_active_one(
        conn: sqlite3.Connection, tmp_path: Path) -> None:
    rules_seed.import_categories(conn, write(tmp_path, SMALL))
    changed = SMALL.replace("swiggy", "zomato")
    got = rules_seed.import_categories(conn, write(tmp_path, changed, "changed.yaml"))
    assert (got.status, got.version) == ("drafted", 2)
    active = repo.active_info(conn)
    assert active is not None and active.version == 1
    draft = repo.get_info(conn, got.ruleset_id)
    assert draft is not None
    assert (draft.state, draft.source, draft.parent_version) == ("draft", "seed", 1)
    assert draft.source_sha256 == hashlib.sha256(changed.encode()).hexdigest()
    again = rules_seed.import_categories(conn, write(tmp_path, changed, "changed.yaml"))
    assert (again.status, again.version) == ("unchanged", 2)


def test_with_nothing_active_a_changed_file_becomes_the_active_one(conn: sqlite3.Connection, tmp_path: Path) -> None:
    first = rules_seed.import_categories(conn, write(tmp_path, SMALL))
    conn.execute("UPDATE ruleset SET state = 'retired', retired_at = '2026-01-01T00:00:00Z' WHERE id = ?",
                 (first.ruleset_id,))
    got = rules_seed.import_categories(conn, write(tmp_path, SMALL.replace("payroll", "wages"), "n.yaml"))
    assert (got.status, got.version) == ("created", 2)
    active = repo.active_info(conn)
    assert active is not None and active.id == got.ruleset_id


@pytest.mark.parametrize("text, detail", [
    ("categories: [", "not valid YAML"),
    ("categories:\n  - key: Food\n    label: x\n    kind: expense\n", "key must be"),
    ("categories:\n  - key: a\n    label: A\n    kind: expense\n    keywords: [x]\n  - key: b\n    label: B\n"
     "    kind: expense\n    keywords: [x]\n", "already in"),
    ("categories: []\n", "no categories"),
])
def test_a_bad_file_is_refused_with_the_reason_and_nothing_is_written(
        conn: sqlite3.Connection, tmp_path: Path, text: str, detail: str) -> None:
    with pytest.raises(rules_seed.RulesSeedError) as e:
        rules_seed.import_categories(conn, write(tmp_path, text))
    assert e.value.code == "bad_file" and detail in str(e.value) and "cats.yaml" in str(e.value)
    assert repo.list_infos(conn) == []


def test_the_message_names_the_line(conn: sqlite3.Connection, tmp_path: Path) -> None:
    text = SMALL.replace("    kind: income\n    keywords: [payroll]", "    kind: bogus\n    keywords: [payroll]")
    with pytest.raises(rules_seed.RulesSeedError) as e:
        rules_seed.import_categories(conn, write(tmp_path, text))
    assert "on line 6" in str(e.value) and "unknown kind" in str(e.value)


def test_a_missing_or_non_text_file_is_refused(conn: sqlite3.Connection, tmp_path: Path) -> None:
    with pytest.raises(rules_seed.RulesSeedError, match="file not found"):
        rules_seed.import_categories(conn, tmp_path / "none.yaml")
    binary = tmp_path / "b.yaml"
    binary.write_bytes(b"\xff\xfe\x00categories")
    with pytest.raises(rules_seed.RulesSeedError, match="not UTF-8"):
        rules_seed.import_categories(conn, binary)
    assert repo.list_infos(conn) == []


def test_a_file_the_language_cannot_hold_is_refused_whole(conn: sqlite3.Connection, tmp_path: Path) -> None:
    many = ", ".join(f"word{i}" for i in range(300))
    text = f"categories:\n  - key: big\n    label: Big\n    kind: expense\n    keywords: [{many}]\n"
    with pytest.raises(rules_seed.RulesSeedError) as e:
        rules_seed.import_categories(conn, write(tmp_path, text))
    assert e.value.code == "not_translatable" and "big" in str(e.value)
    assert repo.list_infos(conn) == []


def test_rows_whose_category_is_not_in_the_file_are_counted_and_left_alone(
        conn: sqlite3.Connection, tmp_path: Path) -> None:
    acc = add_account(conn)
    a, b, c = (add_txn(conn, acc, narration=f"UPI-TEST ROW {i}") for i in range(3))
    conn.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("food", "rule", a))
    conn.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("gone", "manual", b))
    conn.execute('UPDATE "transaction" SET category_key = ?, category_source = ? WHERE id = ?', ("old", "rule", c))
    got = rules_seed.import_categories(conn, write(tmp_path, SMALL))
    assert got.unknown_key_rows == 2
    keys = [r[0] for r in conn.execute('SELECT category_key FROM "transaction" ORDER BY id')]
    assert keys == ["food", "gone", "old"]


def test_it_reads_the_rows_without_changing_any(conn: sqlite3.Connection, tmp_path: Path) -> None:
    acc = add_account(conn)
    add_txn(conn, acc)
    before = conn.execute('SELECT * FROM "transaction"').fetchall()
    rules_seed.import_categories(conn, write(tmp_path, SMALL))
    assert conn.execute('SELECT * FROM "transaction"').fetchall() == before


# parity, through the database


def classify(engine, text: str, direction: str) -> tuple[str | None, str]:
    d = engine.classify(build_facts(parse(text), direction, 12345, 1, "2026-04-05"))
    return d.key, d.source


def test_the_stored_frozen_rules_give_the_corpus_results(conn: sqlite3.Connection) -> None:
    got = rules_seed.import_categories(conn, FROZEN)
    engine = compile_rules(repo.load(conn, got.ruleset_id))
    for case in CASES:
        assert classify(engine, str(case["text"]), str(case["direction"])) == (case["key"], case["source"]), case


def test_the_stored_shipped_rules_equal_the_translation_of_the_file(conn: sqlite3.Connection) -> None:
    got = rules_seed.import_categories(conn)
    assert repo.load(conn, got.ruleset_id) == ruleset_from_categories(load_categories())
    info = repo.get_info(conn, got.ruleset_id)
    assert info is not None and info.checksum == repo.load(conn, got.ruleset_id).checksum()


# activate


def test_activate_makes_changed_rules_the_active_ones_and_retires_the_old(conn: sqlite3.Connection, tmp_path: Path) -> None:
    rules_seed.import_categories(conn, write(tmp_path, SMALL))
    changed = write(tmp_path, SMALL.replace("swiggy", "zomato"), "changed.yaml")
    got = rules_seed.import_categories(conn, changed, activate=True)
    assert (got.status, got.version) == ("activated", 2)
    assert [(i.version, i.state) for i in repo.list_infos(conn)] == [(2, "active"), (1, "retired")]


def test_activate_takes_a_draft_stored_earlier(conn: sqlite3.Connection, tmp_path: Path) -> None:
    rules_seed.import_categories(conn, write(tmp_path, SMALL))
    changed = write(tmp_path, SMALL.replace("swiggy", "zomato"), "changed.yaml")
    rules_seed.import_categories(conn, changed)
    got = rules_seed.import_categories(conn, changed, activate=True)
    assert (got.status, got.version) == ("activated", 2)
    assert [(i.version, i.state) for i in repo.list_infos(conn)] == [(2, "active"), (1, "retired")]
    assert rules_seed.import_categories(conn, changed, activate=True).status == "unchanged"


def test_activate_with_nothing_changed_does_nothing(conn: sqlite3.Connection, tmp_path: Path) -> None:
    path = write(tmp_path, SMALL)
    rules_seed.import_categories(conn, path)
    assert rules_seed.import_categories(conn, path, activate=True).status == "unchanged"
    assert [(i.version, i.state) for i in repo.list_infos(conn)] == [(1, "active")]
