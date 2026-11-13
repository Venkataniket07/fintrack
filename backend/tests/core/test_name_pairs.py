"""Which payees may be one: pairs of the same kind at level 1 or 2, never level 3. All names are invented."""

import random
from itertools import combinations

import pytest

from app import names
from app.names import Candidate, Pair, fit, suggest_pairs


def pairs(*items: tuple[int, str, str]) -> list[tuple[int, int, int]]:
    return [(p.low_id, p.high_id, p.level) for p in suggest_pairs([Candidate(*i) for i in items])]


@pytest.mark.parametrize("kind, first, second, level", [
    ("person", "Ravi Kumar", "RAVI  KUMAR", 1),
    ("person", "Mr. Ravi Kumar", "Ravi Kumar", 1),
    ("person", "Ravi Kumar", "Kumar Ravi", 2),
    ("person", "R Kumar", "Ravi Kumar", 2),
    ("person", "Ravina Shah", "Ravina Shha", 2),
    ("person", "Ravina Shah", "Ravina Shaah", 2),  # a letter more, found from the shorter name
    ("person", "Ravina Shah", "Ravina Sha", 2),
    ("person", "Ravinas", "Ravina", 2),  # nothing but the typo links them
    ("person", "R K", "K R", 2),  # no full word, so only the order links them
    ("merchant", "Test Grocer One", "test grocer one", 1),
    ("merchant", "Test Bakery Cafe", "Test Cafe Bakery", 2),
    ("merchant", "Test Dairy", "Test Daiyr", 2),
    ("institution", "Test Bank Ltd", "TEST BANK LTD.", 1),
    ("institution", "Test Credit Union", "Test Credit Unoin", 2),
])
def test_a_pair_of_one_kind_is_found_at_its_level(kind: str, first: str, second: str, level: int) -> None:
    assert pairs((1, kind, first), (2, kind, second)) == [(1, 2, level)]


@pytest.mark.parametrize("kind, first, second", [
    ("person", "Ravi Kumar", "Ravi Sharma"),  # only the first name is shared: level 3, never shown
    ("person", "Asha Rao", "Asha Menon"),
    ("person", "Ravi Kumar", "Meena Iyer"),
    ("person", "R K", "Ravi Kumar"),  # initials alone do not fit
    ("person", "Asha", "Ashu"),  # one wrong letter in a short name is another name
    ("merchant", "Test Grocer One", "Test Grocer Two"),
    ("institution", "Test Bank One", "Test Finance One"),
])
def test_a_weak_or_unrelated_pair_is_not_shown(kind: str, first: str, second: str) -> None:
    assert pairs((1, kind, first), (2, kind, second)) == []


def test_only_the_same_kind_pairs() -> None:
    assert pairs((1, "person", "Ravi Kumar"), (2, "merchant", "Ravi Kumar"), (3, "institution", "Ravi Kumar")) == []


def test_the_user_never_pairs_with_anyone() -> None:
    assert pairs((1, "self", "Test User"), (2, "self", "Test User"), (3, "person", "Test User")) == []


def test_a_blank_name_pairs_with_nothing() -> None:
    assert pairs((1, "person", ""), (2, "person", "  "), (3, "person", "Mr")) == []


def test_three_of_one_name_make_three_pairs_each_listed_once_lower_id_first() -> None:
    assert pairs((7, "person", "Ravi Kumar"), (3, "person", "ravi kumar"), (5, "person", "Ravi Kumar")) == [
        (3, 5, 1), (3, 7, 1), (5, 7, 1)]


def test_the_list_is_sorted_by_level_then_name_then_ids() -> None:
    got = pairs((1, "person", "Meena Iyer"), (2, "person", "Iyer Meena"),
                (3, "person", "Asha Rao"), (4, "person", "ASHA RAO"),
                (5, "merchant", "Test Cafe Bakery"), (6, "merchant", "Test Bakery Cafe"),
                (7, "merchant", "Test Grocer One"), (8, "merchant", "Test Grocer One"))
    assert got == [(3, 4, 1), (7, 8, 1), (1, 2, 2), (5, 6, 2)]


def test_a_pair_has_the_kind_and_both_names_for_the_screen() -> None:
    p = suggest_pairs([Candidate(4, "person", "Ravi Kumar"), Candidate(2, "person", "R Kumar")])[0]
    assert p == Pair(low_id=2, high_id=4, kind="person", level=2, low_name="R Kumar", high_name="Ravi Kumar")


def test_the_same_input_in_another_order_gives_the_same_list() -> None:
    items = [(n, "person", name) for n, name in enumerate(
        ["Ravi Kumar", "Kumar Ravi", "R Kumar", "Meena Iyer", "meena iyer", "Asha Rao"], start=1)]
    assert pairs(*items) == pairs(*reversed(items))


# The search must give what comparing every name with every other would give, only faster.
def _everyone_with_everyone(items: list[Candidate]) -> list[tuple[int, int, int]]:
    found = []
    for kind in ("person", "merchant", "institution"):
        for a, b in combinations(sorted((c for c in items if c.kind == kind), key=lambda c: c.id), 2):
            if (level := fit(a.name, b.name)) in (1, 2):
                found.append((a.name.lower(), a.id, b.id, level))
    return sorted((i, j, level) for _, i, j, level in found)


def _invented_names(seed: int, count: int) -> list[Candidate]:
    rng = random.Random(seed)
    firsts = ["ravi", "ravina", "asha", "meena", "kiran", "anil", "neha", "rahul"]
    lasts = ["kumar", "shah", "iyer", "rao", "nair", "patel", "singh"]
    out = []
    for i in range(count):
        first, last = rng.choice(firsts), rng.choice(lasts)
        name = rng.choice([
            f"{first} {last}", f"{last} {first}", f"{first[0]} {last}", f"{first} {last[0]}",
            f"mr. {first} {last}", f"{first.upper()}  {last}", f"{first[:-1]}{rng.choice('xyz')} {last}",
            f"{first} {last[:-2]}{last[-1]}{last[-2]}", f"{first} {rng.choice(lasts)}", f"{first}", f"{first} {last} {rng.choice(lasts)}",
            f"{first[0]} {last[0]} {rng.choice(lasts)}", "",
        ])
        out.append(Candidate(i + 1, rng.choice(["person", "person", "merchant", "institution", "self"]), name))
    return out


@pytest.mark.parametrize("seed", range(6))
def test_the_search_gives_what_comparing_every_name_with_every_other_gives(seed: int) -> None:
    items = _invented_names(seed, 140)
    assert sorted((p.low_id, p.high_id, p.level) for p in suggest_pairs(items)) == _everyone_with_everyone(items)


def test_the_search_does_not_compare_every_name_with_every_other(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def counted(a: str, b: str) -> int | None:
        calls.append(1)
        return fit(a, b)

    monkeypatch.setattr(names, "fit", counted)
    items = [Candidate(i, "merchant", f"test shop {i} {'abcdefghij'[i % 10]}{'klmnopqrst'[i // 10 % 10]}")
             for i in range(600)]
    suggest_pairs(items)
    assert len(calls) < 600 * 599 // 2 // 20


def test_a_name_shared_by_more_payees_than_the_block_limit_is_not_paired() -> None:
    items = [Candidate(i, "merchant", "Test Shop One") for i in range(1, names.MAX_BLOCK + 2)]
    assert suggest_pairs(items) == []


def test_a_name_shared_by_exactly_the_block_limit_is_still_paired() -> None:
    items = [Candidate(i, "merchant", "Test Shop One") for i in range(1, names.MAX_BLOCK + 1)]
    assert len(suggest_pairs(items)) == names.MAX_BLOCK * (names.MAX_BLOCK - 1) // 2


def test_many_payees_with_one_name_are_answered_at_once() -> None:
    import time
    items = [Candidate(i, "merchant", "Test Shop One") for i in range(1, 3001)]
    start = time.perf_counter()
    suggest_pairs(items)
    assert time.perf_counter() - start < 2.0  # 3,000 of them took over four minutes


def test_a_small_group_is_still_found_beside_a_large_one() -> None:
    big = [Candidate(i, "merchant", "Test Shop One") for i in range(1, 200)]
    small = [Candidate(1000, "merchant", "Test Bakery Cafe"), Candidate(1001, "merchant", "Test Cafe Bakery")]
    assert [(p.low_id, p.high_id) for p in suggest_pairs(big + small)] == [(1000, 1001)]
