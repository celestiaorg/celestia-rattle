"""Round-trip ABCI requests and responses with the actual celestia-core-proto decoder."""

import random
from subprocess import check_output

from generate_abci import schema
from protocol import frame, frames, msg, num
from signed_redelegation import history


def cases(response=False):
    types = schema()

    def walk(index, prefix):
        _, _, rows = types[index]
        for k, t, _ in rows:

            def wrap(data, k=k):
                return prefix(msg(k, data))

            values = [num(k, v) for v in [0, 1, 2**32, 2**32 - 1, 2**64 - 1]]
            values.extend(msg(k, v) for v in [b"", b"abc", b"\xff", msg(1), num(1, 1)])
            values.extend(
                [
                    msg(k, b"first") + msg(k, b"last"),
                    msg(k, num(1, 2)) + msg(k, num(2, 3)),
                    num(k, 7) + num(k, 0),
                ]
            )
            for v in values:
                yield prefix(v)
            if t.startswith("Nested"):
                yield from walk(int(t[7:-1]), wrap)
            if t in ("Timestamp", "Duration"):
                for s in [
                    -62135596801,
                    -62135596800,
                    -9223372037,
                    -1,
                    0,
                    1,
                    9223372036,
                    9223372037,
                    253402300799,
                    253402300800,
                ]:
                    for n in [
                        -1000000000,
                        -1,
                        0,
                        1,
                        854775807,
                        854775808,
                        999999999,
                        1000000000,
                    ]:
                        yield wrap(num(1, s % 2**64) + num(2, n % 2**64))

    yield from walk(int(response), lambda x: x)
    if response:
        for packed in [b"", b"\0\1", b"\x80", b"\xff" * 9 + b"\x01"]:
            yield msg(16, num(2, 0) + msg(2, packed) + num(2, 5) + msg(2, b"\x07"))
    for payload in [
        b"\x23\x2c",
        b"\x63\x2c",
        b"\x23\x24",
        b"\x08" + b"\xff" * 9 + b"\x7f",
        b"\x50" + b"\xff" * 9 + b"\x7f",
        b"\x0a" + b"\x80" * 9 + b"\x02",
        num(2**29, 4),
        msg(2**32 + 1, b""),
        msg(2**31, b""),
    ]:
        yield payload
        yield msg(1, payload)
        yield msg(5, payload)
        yield msg(5, msg(1, payload))
    for n in ["empty", "evidence"]:
        records = history(n)
        if response:
            from protocol import oracle

            records = [reply for _, reply, _ in oracle(b"".join(map(frame, records)))]
        for q in records:
            yield q
            yield q + msg(2)
            yield q + q
            yield q + num(100, 10)
            yield q + b"\x23\x24"
            yield q[:-1]
            yield q[:5]


def run(response=False):
    command = "abci-response" if response else "abci-wire"
    seeds = list(cases(response))
    rng = random.Random(9245)
    rows = list(dict.fromkeys(seeds))
    for _ in range(20000):
        raw = rng.choice(seeds)
        if not raw or len(raw) > 300:
            continue
        j = rng.randrange(len(raw))
        rows.append(raw[:j] + bytes([rng.randrange(256)]) + raw[j + 1 :])
    data = b"".join(map(frame, rows))
    expected = frames(check_output(["target/oracle", "--" + command], input=data))
    got = frames(check_output(["./celestia", command], input=data))
    diff = [
        (r[:32].hex(), a[:28].hex(), b[:28].hex())
        for r, a, b in zip(rows, expected, got, strict=True)
        if a != b
    ]
    print(len(rows), len(diff))
    assert not diff, diff[:5]


if __name__ == "__main__":
    run()
    run(True)
