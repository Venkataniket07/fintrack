"""The Bloom filter: no false negative, a small false-positive rate, and a file that is refused when damaged.
All data is invented."""

import random
import string

import pytest

from app.bloom import MAGIC, Bloom, BloomError


def words(seed: int, n: int) -> list[str]:
    rng = random.Random(seed)
    return ["".join(rng.choice(string.ascii_lowercase) for _ in range(rng.randint(8, 24))) for _ in range(n)]


def test_everything_added_is_found() -> None:
    items = words(1, 2000)
    f = Bloom.sized(len(items), 1e-4)
    for w in items:
        f.add(w)
    assert all(w in f for w in items)
    assert f.items == 2000


def test_text_that_was_not_added_is_rarely_found() -> None:
    added = words(1, 2000)
    f = Bloom.sized(len(added), 1e-3)
    for w in added:
        f.add(w)
    known = set(added)
    others = [w for w in words(2, 20000) if w not in known]
    wrong = sum(w in f for w in others)
    assert wrong <= 0.003 * len(others)  # asked for 0.1%; three times that leaves room for chance


def test_the_same_items_give_the_same_bytes_and_survive_a_round_trip() -> None:
    def build() -> Bloom:
        f = Bloom.sized(50, 1e-3)
        for w in words(3, 50):
            f.add(w)
        return f

    a, b = build(), build()
    assert a.to_bytes() == b.to_bytes()
    back = Bloom.from_bytes(a.to_bytes())
    assert (back.bits, back.hashes, back.items) == (a.bits, a.hashes, a.items)
    assert all(w in back for w in words(3, 50))


def test_the_positions_do_not_depend_on_the_process() -> None:
    f = Bloom(1000, 3)
    f.add("fixed text")
    assert f.to_bytes()[:8] == MAGIC
    body = f.to_bytes()[25:]  # past the 25-byte header
    assert [i for i in range(1000) if body[i >> 3] >> (i & 7) & 1] == [83, 417, 750]  # worked out from blake2b by hand


@pytest.mark.parametrize("raw", [b"", b"short", b"NOTMAGIC" + bytes(17), MAGIC + bytes(17)])
def test_bytes_that_are_not_a_filter_are_refused(raw: bytes) -> None:
    with pytest.raises(BloomError):
        Bloom.from_bytes(raw)


def test_a_filter_file_that_is_cut_or_padded_is_refused() -> None:
    raw = Bloom.sized(10, 1e-2).to_bytes()
    for damaged in (raw[:-1], raw + b"\0"):
        with pytest.raises(BloomError):
            Bloom.from_bytes(damaged)


@pytest.mark.parametrize("items, rate", [(0, 0.1), (10, 0), (10, 1), (10, -1)])
def test_a_filter_cannot_be_sized_from_nonsense(items: int, rate: float) -> None:
    with pytest.raises(BloomError):
        Bloom.sized(items, rate)
