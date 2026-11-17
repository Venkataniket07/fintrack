"""A Bloom filter on the standard library: a set of text that answers "not in it" for certain and "in it" with a
small chance of being wrong. It holds no text, only bits, so a list can ship without the list itself.

The positions come from blake2b, never Python's `hash()`, so a file built on one machine reads the same on any other."""

import hashlib
import math
import struct

MAGIC = b"FTBLOOM1"
_HEAD = struct.Struct("<8sBQQ")  # magic, hashes per item, bits, items added
MAX_HASHES = 64


class BloomError(ValueError):
    """The bytes are not a filter this app wrote."""


class Bloom:
    def __init__(self, bits: int, hashes: int, data: bytes | bytearray | None = None, items: int = 0) -> None:
        if bits < 8 or not 1 <= hashes <= MAX_HASHES:
            raise BloomError("a filter needs at least 8 bits and 1 to 64 hashes")
        size = (bits + 7) // 8
        if data is not None and len(data) != size:
            raise BloomError("the filter is cut short or has extra bytes")
        self.bits, self.hashes, self.items = bits, hashes, items
        self._data = bytearray(data) if data is not None else bytearray(size)

    @classmethod
    def sized(cls, items: int, rate: float) -> "Bloom":
        """A filter for `items` entries that wrongly says "in it" about `rate` of the time for text not added."""
        if items < 1 or not 0 < rate < 1:
            raise BloomError("items must be at least 1 and the rate between 0 and 1")
        bits = max(8, math.ceil(-items * math.log(rate) / math.log(2) ** 2))
        return cls(bits, max(1, min(MAX_HASHES, round(bits / items * math.log(2)))))

    def _positions(self, item: str) -> list[int]:
        digest = hashlib.blake2b(item.encode("utf-8", "surrogatepass"), digest_size=16).digest()
        first, step = int.from_bytes(digest[:8], "little"), int.from_bytes(digest[8:], "little") | 1
        return [(first + i * step) % self.bits for i in range(self.hashes)]

    def add(self, item: str) -> None:
        for p in self._positions(item):
            self._data[p >> 3] |= 1 << (p & 7)
        self.items += 1

    def __contains__(self, item: str) -> bool:
        return all(self._data[p >> 3] >> (p & 7) & 1 for p in self._positions(item))

    def to_bytes(self) -> bytes:
        return _HEAD.pack(MAGIC, self.hashes, self.bits, self.items) + bytes(self._data)

    @classmethod
    def from_bytes(cls, raw: bytes) -> "Bloom":
        if len(raw) < _HEAD.size:
            raise BloomError("not a filter file")
        magic, hashes, bits, items = _HEAD.unpack_from(raw)
        if magic != MAGIC:
            raise BloomError("not a filter file")
        return cls(bits, hashes, raw[_HEAD.size:], items)
