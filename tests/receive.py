"""Consensus reactor receive transcripts using real ctypes messages."""

from collections import Counter
from random import Random
from subprocess import check_output
from commit_vectors import exe, corpus
from protocol import frame, frames, msg, num, fields


def trace(seed):
    rng = Random(seed)
    events = []
    channels = [0, 32, 32, 33, 33, 33, 34, 32, 32, 35]

    def bits(n):
        return num(1, n) + b"".join(
            num(2, rng.getrandbits(64)) for _ in range((n + 63) // 64)
        )

    def send(k, body, sync=False, wrong=False):
        channel = channels[k]
        raw = msg(k, body)
        if wrong:
            channel = 32 + (channel - 31) % 4
        event = (
            num(1, channel)
            + msg(2, raw)
            + num(3, 1)
            + num(4, h)
            + num(5, 65)
            + num(6, 63)
            + num(7, sync)
            + num(8, 1800000000)
        )
        if rng.randrange(2):
            event += msg(9, bits(65))
        events.append(msg(1, event))

    neg = 2**64 - 1
    header = num(1, 65) + msg(2, b"a" * 32)
    bid = msg(1, b"b" * 32) + msg(2, header)
    for h in range(1, 11):
        for r in range(3):
            hr = num(1, h) + num(2, r)
            step = hr + num(3, 3) + num(4, 10) + num(5, neg if h == 1 else 2)
            proposal = (
                num(1, 32)
                + num(2, h)
                + num(3, r)
                + num(4, r - 1 if r else neg)
                + msg(5, bid)
                + msg(6)
                + msg(7, b"s" * 64)
            )
            vote = (
                num(1, 1)
                + num(2, h)
                + num(3, r)
                + msg(4, bid)
                + msg(5)
                + msg(6, b"v" * 20)
                + num(7, 64)
                + msg(8, b"s" * 64)
            )
            part = (
                num(1, 64)
                + msg(2, b"payload")
                + msg(3, num(1, 65) + num(2, 64) + msg(3, b"c" * 32))
            )
            messages = [
                step,
                hr + msg(3, header) + msg(4, bits(65)) + num(5, 1),
                msg(1, proposal),
                num(1, h) + num(2, max(0, r - 1)) + msg(3, bits(65)),
                hr + msg(3, part),
                msg(1, vote),
                hr + num(3, 2) + num(4, 62),
                hr + num(3, 1) + msg(4, bid),
                hr + num(3, 1) + msg(4, bid) + msg(5, bits(65)),
            ]
            for k in (1, 3, 4, 6, 7, 8, 9, 2, 5):
                send(k, messages[k - 1])
            for k, body in enumerate(messages, 1):
                send(k, body, True)
                send(k, body, False, True)
                send(k, body[:-1])
            send(1, hr + num(3, 4) + num(5, 0 if h == 1 else neg))
            send(2, hr + msg(3, header) + msg(4, bits(64)))
            send(4, hr + msg(3, bits(10001)))
            send(7, hr + num(3, 3))
            send(8, hr + num(3, 1) + msg(4, msg(1, b"invalid")))
            send(9, num(1, h) + num(2, neg) + num(3, 1) + msg(5, bits(64)))
    if seed == 0:
        v = corpus("ctypes/votes")
        for k, name in [(3, "proposals"), (6, "votes")]:
            for c in v[name]:
                send(k, msg(1, bytes.fromhex(c["proto"])))
    return events


def main():
    cases = [trace(i) for i in range(4)]
    data = b"".join(frame(b"".join(h)) for h in cases)
    rust = check_output(["target/nodestore_oracle", "--receive"], input=data)
    rt = check_output([exe, "consensus", "receive"], input=data)
    counts = Counter()
    errors = []
    for h, a, b in zip(cases, frames(rust), frames(rt), strict=True):
        for i, (x, y) in enumerate(zip(fields(a), fields(b), strict=True)):
            status = dict(fields(x[1])).get(14, 0)
            counts[status] += 1
            if x != y:
                errors.append((i, status, dict(fields(y[1])).get(14, 0), h[i][:60]))
    assert not errors, (len(errors), errors[:3])
    assert rust == rt
    print(sum(counts.values()), "messages matched", counts)


if __name__ == "__main__":
    main()
