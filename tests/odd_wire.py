"""Random messages with changed encodings, compared with Go.

The changes keep most messages decodable: a field can be missing, repeated,
empty, unknown or cut, and a number can be longer than necessary.

To search beyond the fixtures, build the Go oracles (see go_vectors.py) and run
GO_ORACLES=<dir> python3 tests/odd_wire.py <seed> [seed after the last one]
"""

import sys

import message_fuzz
import proposal_fuzz
from go_vectors import RECORDS
from message_fuzz import INDEX, TYPES
from protocol import fields, num

EMPTY = b""
SKIPPED = [
    num(200, 1),
    b"\xc1\x0c" + bytes(8),
    b"\xc5\x0c" + bytes(4),
    b"\xc3\x0c\xc4\x0c",
    b"\xc3\x0c\x18\1\xc4\x0c",
    b"\0\0",
    b"\x0c",
]


def varint(n, extra=0):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    out.append(n)
    if extra:
        out[-1] |= 128
        out += bytes([128] * (extra - 1) + [0])
    return bytes(out)


def encode(parts, random=None):
    """Encode fields, with random also with longer numbers."""

    def number(n, most):
        long = random and n < 2**42 and random.random() < 0.5
        return varint(n, random.randrange(most) if long else 0)

    out = b""
    for field, value in parts:
        if isinstance(value, bytes):
            out += number(field << 3 | 2, 4) + number(len(value), 3) + value
        else:
            out += number(field << 3, 4) + number(value, 3)
    return out


def child(ty, field, raw):
    """Return the type of a submessage, also of a known Any value."""
    if ty is None:
        return None
    if TYPES[ty][0] == "google.protobuf.Any":
        url = dict(fields(raw)).get(1, b"") if field == 2 else 0
        name = url.decode(errors="replace") if isinstance(url, bytes) else ""
        return INDEX.get(name.lstrip("/"))
    return next((m[2] for m in TYPES[ty][2] if m[0] == field and m[1] == 11), None)


def change(ty, raw, random):
    """Change one place of a message or of one of its submessages."""
    try:
        parts = [*fields(raw)]
    except (ValueError, RuntimeError):
        return raw
    inner = [
        i
        for i, (k, v) in enumerate(parts)
        if isinstance(v, bytes) and child(ty, k, raw) is not None
    ]
    if inner and random.random() < 0.65:
        i = random.choice(inner)
        field, value = parts[i]
        parts[i] = field, change(child(ty, field, raw), value, random)
        return encode(parts)
    way = random.randrange(13) if parts else random.choice([3, 4, 6])
    i = random.randrange(len(parts)) if parts else 0
    field, value = parts[i] if parts else (1, EMPTY)
    text = isinstance(value, bytes)
    members = TYPES[ty][2] if ty is not None else []
    if way == 0:
        parts.pop(i)
    elif way == 1:
        parts.append(parts[i])
    elif way == 2:
        parts[i] = field, EMPTY if text else 0
    elif way == 3:
        unknown = random.choice([9, 16, 100, 1023, 1024, 2047, 2**29 - 1])
        parts.insert(i, (unknown, random.choice([0, 7, EMPTY, b"x"])))
    elif way == 4 and members:
        member = random.choice(members)
        empty = member[1] in (9, 11, 12)
        parts.append((member[0], EMPTY if empty else random.choice([0, 1, 2**64 - 1])))
    elif way == 5:
        return encode(parts, random)
    elif way == 6:
        return raw + random.choice(SKIPPED)
    elif way == 7:
        parts[i] = field, 1 if text else num(1, 3)
    elif way == 8:
        random.shuffle(parts)
    elif way == 9 and text:
        parts[i] = field, value[: random.randrange(len(value) + 1)]
    elif way == 9:
        wide = [2**63, 2**64 - 1, 2**32 + value % 2**31, 2**31]
        parts[i] = field, random.choice(wide)
    elif way == 10 and text and value:
        at = random.randrange(len(value))
        bit = bytes([value[at] ^ 1 << random.randrange(8)])
        parts[i] = field, value[:at] + bit + value[at + 1 :]
    elif way == 11 and text:
        parts[i] = field, value * random.choice([2, 3, 50])
    elif way == 12 and parts:
        parts[i] = field, random.choice(parts)[1]
    return encode(parts)


message = message_fuzz.Generator.message


def changed(self, ty, me, depth=0):
    raw = message(self, ty, me, depth)
    if depth == 0:
        for _ in range(self.pick(1, 1, 1, 2, 3)):
            raw = change(ty, raw, self.random)
    return raw


if __name__ == "__main__":
    message_fuzz.Generator.message = changed
    for v in (9, 10, 11):
        if len(sys.argv) > 1:
            for seed in range(int(sys.argv[1]), int(sys.argv[-1]) + 1):
                message_fuzz.check(v, seed, 1200)
                proposal_fuzz.check(v, seed, 300)
        else:
            path = RECORDS / f"odd-wire-v{v}.json"
            message_fuzz.check(v, 20 + v, 720, path=path)
            path = RECORDS / f"odd-wire-gov-v{v}.json"
            proposal_fuzz.check(v, 20 + v, 300, path=path)
