"""Check SDK query wire errors across the full module router."""

from string import hexdigits

from protocol import fields, frame, msg, num, oracle
from query_routes import paths, query
from signed_check import execute
from signed_redelegation import history


def probes():
    for raw in (
        b"\x00",
        b"\x06",
        b"\x80",
        b"\x10",
        b"\x0f",
        b"\x0c",
        b"\x0b\x0c",
        b"\x09",
        b"\x0d",
        b"\x0a\x05a",
        b"\xa4\x06",
        b"\x23\x2c",
        b"\x23" * 101,
        b"\xa3\x06\xa4\x06",
        b"\x23" * 99 + b"\x24" * 99,
        b"\x80" * 11,
        num(2**29, 0),
        msg(3, b"\x80"),
        msg(4, b"\x80"),
        msg(1, b"\x12\x01\x00"),
        msg(1, b"\x0c"),
        msg(1, b"\x10\x01") + msg(1, b"\x18\x01"),
        msg(2, b"\x10\x01") + msg(2, b"\x18\x01"),
        msg(1, b"\x00"),
        num(1, 0),
        num(2, 0),
        msg(2, b"\x08"),
        msg(1, msg(1, b"\x08")),
    ):
        for p in paths:
            yield p, raw


def shown(code):
    """A character as `%#U` of Go shows it: only when it can be printed."""
    return f"U+{code:04X}" + (f" '{chr(code)}'" if chr(code).isprintable() else "")


# These texts as `strconv.Quote` of Go writes them.
QUOTED = {
    b"\x08": rb'"\b"',
    b"\x80": rb'"\x80"',
    b"\xff": rb'"\xff"',
    b"a\x80": rb'"a\x80"',
    b"0123456789\xff": rb'"0123456789\xff"',
    chr(0x10FF81).encode(): rb'"\U0010ff81"',
}


def log_as_go(log, raw):
    """celestia-rs always shows the character in an error for hex, names a wrong
    byte of a text that is not UTF-8, and does not escape the bytes of such a
    text in quotes. Go is right. `raw` is the request."""
    if not any(part in log for part in (b'parsing "', b' hex "', b"invalid byte: U+")):
        return log
    try:
        values = [v for _, v in fields(raw) if isinstance(v, bytes)]
    except ValueError:
        # Groups, which no text comes from.
        return log
    for value in values:
        for form in (value, value.replace(b"\x08", rb"\x08")):
            if value in QUOTED:
                log = log.replace(b'"' + form + b'"', QUOTED[value])
        bad = next((b for b in value if chr(b) not in hexdigits), None)
        for old in {bad, 0xF4 if bad is not None and bad >= 128 else bad}:
            if old is not None:
                text = f"invalid byte: U+{old:04X} '{chr(old)}'"
                log = log.replace(text.encode(), b"invalid byte: " + shown(bad).encode())
    return log


def as_go(answer, raw):
    """The answer with the log that Go has."""
    tag, data = answer
    out = b""
    for i, v in fields(data):
        if i == 3 and isinstance(v, bytes):
            v = log_as_go(v, raw)
        out += msg(i, v) if isinstance(v, bytes) else num(i, v)
    return tag, out


def run(net):
    start = history(net)[:3]
    rows = list(probes())
    # Exercise malformed UTF-8 and a real character in the SDK escape range.
    for value in (
        b"\xff",
        b"a\x80",
        b"0123456789\xff",
        chr(0x10FF81).encode(),
        "é".encode(),
    ):
        rows.extend((p, msg(i, value)) for p in paths for i in (1, 2, 3, 4))
    qs = start + [query(p, raw) for p, raw in rows]
    expected = oracle(b"".join(map(frame, qs)))[3:]
    got = execute(qs)[3:]
    wrong = []
    for (path, raw), (_, r, _), result in zip(rows, expected, got, strict=True):
        want = as_go(next(fields(r)), raw)
        if want != result:
            wrong.append((path, raw[:13], want[1][:160], result[1][:160]))
    print(net, len(rows), len(wrong))
    for row in wrong[:10]:
        print(row)
    assert not wrong


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
