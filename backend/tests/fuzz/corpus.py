"""Small reproducible mutations of invented statements, without a fuzzing dependency."""

import csv
import io
import random
import re
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

from reportlab import rl_config

from tests.fixtures import statements as s

INPUT_LIMIT = 256 * 1024
SEED_NAMES = ("hdfc.csv", "hdfc.xlsx", "hdfc_statement.xlsx", "base.xls", "hdfc.pdf",
              "indian.pdf", "sbi.pdf", "union.pdf", "bob.pdf", "axis.pdf", "locked.pdf")
EDGE_TEXT = ("", "0", "-1", "NaN", "1e309", "9" * 400, "31/12/9999", "29/02/2025",
             '"quoted,cell\nnext line"', "\x00", "₹漢字", "(" * 2048, "POS-" + "9" * 4096)


@dataclass(frozen=True)
class Seed:
    name: str
    data: bytes
    rows: int
    password: str | None = None


def _zip(parts: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(parts.items()):
            archive.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data,
                             compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def _parts(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def _stable_xlsx(data: bytes) -> bytes:
    parts = _parts(data)
    parts["docProps/core.xml"] = re.sub(rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", b"2026-01-01T00:00:00Z",
                                       parts["docProps/core.xml"])
    return _zip(parts)


def make_seeds() -> dict[str, Seed]:
    h = s.hdfc_rows()
    seeds = [Seed("hdfc.csv", s.hdfc_csv(h), len(h)),
             Seed("hdfc.xlsx", _stable_xlsx(s.hdfc_xlsx(h)), len(h)),
             Seed("hdfc_statement.xlsx", _stable_xlsx(s.hdfc_statement_xlsx(h)), len(h)),
             Seed("base.xls", (Path(__file__).parents[1] / "fixtures/fuzz/base.xls").read_bytes(), 29)]
    # PDF identifiers and dates otherwise change the input bytes between identical runs.
    previous = rl_config.invariant
    rl_config.invariant = 1
    try:
        for name, render, rows in (("hdfc", s.hdfc_pdf, h), ("indian", s.indian_pdf, s.indian_rows()),
                                   ("sbi", s.sbi_pdf, s.sbi_rows()), ("union", s.union_pdf, s.union_rows()),
                                   ("bob", s.bob_pdf, s.bob_rows()), ("axis", s.axis_pdf, s.axis_rows())):
            seeds.append(Seed(f"{name}.pdf", render(rows), len(rows)))
        seeds.append(Seed("locked.pdf", s.hdfc_pdf(h, password="test1234"), len(h), "test1234"))
    finally:
        rl_config.invariant = previous
    return {seed.name: seed for seed in seeds}


def _csv(data: bytes, rng: random.Random) -> bytes:
    rows = list(csv.reader(io.StringIO(data.decode())))
    row = rng.choice(rows[2:])
    row[rng.randrange(len(row))] = rng.choice(EDGE_TEXT)
    out = io.StringIO()
    csv.writer(out, delimiter=rng.choice([",", ",", ";", "\t"])).writerows(rows)
    return out.getvalue().encode()


def _xlsx(data: bytes, rng: random.Random, variant: int) -> bytes:
    parts = _parts(data)
    name = rng.choice([n for n in parts if n.startswith("xl/worksheets/") and n.endswith(".xml")])
    xml = parts[name]
    if variant == 0:
        xml = re.sub(rb'(<dimension ref=")[^"]+', rb'\g<1>A1:XFD1048576', xml, count=1)
        xml = xml.replace(b'r="A1"', b'r="XFD1048576"', 1)
    elif variant == 1:
        matches = list(re.finditer(rb"<v>[^<]*</v>|<t>[^<]*</t>", xml))
        match = rng.choice(matches)
        tag = match.group()[:3]
        xml = xml[:match.start()] + tag + rng.choice(EDGE_TEXT).encode() + b"</" + tag[1:] + xml[match.end():]
    elif variant == 2:
        xml = xml[:rng.randrange(len(xml))]
    else:
        del parts[rng.choice(sorted(parts))]
    if name in parts:
        parts[name] = xml
    return _zip(parts)


def _xls(data: bytes, rng: random.Random, variant: int) -> bytes:
    result = bytearray(data)
    if variant == 0:
        offset = rng.choice([28, 30, 32, 44, 48, 56, 60, 64, 68, 72, 76])
        size = 2 if offset < 40 else 4
    elif variant == 1:
        directory = 512 * (struct.unpack_from("<I", data, 48)[0] + 1)
        offset, size = directory + rng.choice([64, 68, 72, 76, 116, 120]), 4
    elif variant == 2:
        fat = 512 * (struct.unpack_from("<I", data, 76)[0] + 1)
        offset, size = fat + 4 * rng.randrange(8), 4
    else:
        records: list[int] = []
        pos = data.find(b"\x09\x08\x10\x00")
        while 0 <= pos < len(data) - 4:
            _, length = struct.unpack_from("<HH", data, pos)
            if pos + 4 + length > len(data):
                break
            records.append(pos)
            pos += 4 + length
        offset, size = rng.choice(records) + 2, 2
    if offset + size <= len(result):
        value = rng.choice([0, 1, 0x7FFF, 0xFFFF]) if size == 2 else rng.choice([0, 1, 0x7FFFFFFF, 0xFFFFFFFE])
        result[offset:offset + size] = value.to_bytes(size, "little")
    return bytes(result)


def _pdf(data: bytes, rng: random.Random, variant: int) -> bytes:
    patterns = (rb"/Length\s+(\d+)", rb"/Count\s+(\d+)", rb"startxref\s+(\d+)", rb"/Size\s+(\d+)")
    matches = list(re.finditer(patterns[variant], data))
    if not matches:
        return data[:-rng.randint(1, 128)]
    match = rng.choice(matches)
    return data[:match.start(1)] + rng.choice([b"0", b"-1", b"2147483647", b"9999999999999999"]) + data[match.end(1):]


def mutate(seed: Seed, index: int, random_seed: str) -> bytes:
    rng = random.Random(f"{random_seed}:{seed.name}:{index}")
    data = seed.data
    if index == 0:
        result = data
    elif index == 1:
        result = b""
    elif index == 2:
        result = data[:8]
    elif index == 3:
        result = data[:len(data) // 2]
    elif index == 4:
        result = data[:-1]
    elif index % 8 == 5:
        result = data + rng.randbytes(64)
    elif index % 8 == 6:
        changed = bytearray(data)
        for _ in range(8):
            changed[rng.randrange(len(changed))] ^= rng.randrange(1, 256)
        result = bytes(changed)
    elif index % 8 == 7:
        pos = rng.randrange(len(data))
        result = data[:pos] + b"\x00" * min(64, len(data) - pos) + data[pos + 64:]
    else:
        ext = seed.name.rsplit(".", 1)[1]
        variant = (index // 8 + index % 8) % 4
        if ext == "csv":
            result = _csv(data, rng)
        elif ext == "xlsx":
            result = _xlsx(data, rng, variant)
        elif ext == "xls":
            result = _xls(data, rng, variant)
        else:
            result = _pdf(data, rng, variant)
    if len(result) > INPUT_LIMIT:
        raise ValueError("generated input exceeds the fuzz size budget")
    return result
