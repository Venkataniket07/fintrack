"""Every supported format must either produce bounded, valid rows or a typed refusal."""

import hashlib
import os
from pathlib import Path

import pytest

from app import isolated
from tests.fuzz import runner
from tests.fuzz.corpus import INPUT_LIMIT, SEED_NAMES, Seed, make_seeds, mutate
from tests.fuzz.runner import run_corpus


@pytest.fixture(scope="module")
def seeds() -> dict[str, Seed]:
    return make_seeds()


def test_seeds_and_mutations_are_reproducible(seeds: dict[str, Seed]) -> None:
    again = make_seeds()
    for name, seed in seeds.items():
        assert seed.data == again[name].data, name
        samples = [mutate(seed, i, "repeatable") for i in range(32)]
        assert samples == [mutate(again[name], i, "repeatable") for i in range(32)]
        assert all(len(data) <= INPUT_LIMIT for data in samples)
        assert len({hashlib.sha256(data).digest() for data in samples}) >= 16, name


@pytest.mark.parametrize("name", SEED_NAMES)
def test_mutated_statement_is_accepted_or_cleanly_refused(name: str, seeds: dict[str, Seed], tmp_path: Path) -> None:
    count = int(os.environ.get("FINTRACK_FUZZ_CASES", "32"))
    assert 8 <= count <= 256, "FINTRACK_FUZZ_CASES must be between 8 and 256"
    result = run_corpus(seeds[name], count, os.environ.get("FINTRACK_FUZZ_SEED", "fintrack-1"), tmp_path)
    assert sum(result.values()) == count
    assert result["accepted"] >= 1  # an unchanged statement must reach the parser, not just the sniffer
    assert result["unsupported_file"] >= 1


def test_unexpected_preview_errors_fail_the_check(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import preview

    def broken(*args, **kwargs):
        raise RuntimeError("injected parser regression")

    monkeypatch.setattr(preview, "hold_file", broken)
    with pytest.raises(RuntimeError, match="injected parser regression"):
        runner.check(b"invented", "test.csv", None)


def test_an_unchanged_seed_must_parse() -> None:
    with pytest.raises(AssertionError, match="unchanged seed refused"):
        runner.check(b"", "test.csv", None, expected_rows=1)


def test_exceeding_the_budget_fails_instead_of_passing(seeds: dict[str, Seed], tmp_path: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "TIMEOUT", -1)
    with pytest.raises(AssertionError, match="too long"):
        run_corpus(seeds["hdfc.csv"], 8, "budget", tmp_path)
    assert isolated.running() == 0
