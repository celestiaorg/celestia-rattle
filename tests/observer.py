"""Compare observer progression with real consensus::ConsensusState."""

from collections import Counter
from random import Random
from subprocess import check_output
from commit_vectors import exe
from height_votes import fixture
from protocol import fields, frame, frames, num, msg

S = 10**9


def history(seed, enable):
    rng = Random(seed)
    header, vote, a, b, nil, propose = fixture(enable)
    events = []
    params = [3000, 500, 2000, 500, 3000, 500, 500, 2100] if seed % 2 else [0] * 8
    if seed % 3 == 2:
        params = [rng.randrange(4000) for _ in range(8)]
    timeouts = b"".join(
        msg(i, num(1, t // 1000) + num(2, t % 1000 * 10**6))
        for i, t in enumerate(params, 1)
    )

    def tick(ns=0):
        events.append(num(1, ns))

    def send(r, i, k=1, bid=nil, bad=False, peer=b"p"):
        raw = dict(fields(vote(r, i, bid, k, peer, bad)))[5]
        events.append(msg(2, raw) + msg(3, peer))

    def quorum(r, k, ids):
        for i, bid in enumerate(ids):
            send(r, i, k, bid)

    commit = (params[6] or 1000) * 10**6

    def proposals(r):
        for i in range(4):
            events.append(msg(4, propose(r, i, b, r)))
        for i in range(4):
            events.append(msg(4, propose(r, i, a, r - 1)))
        for i in range(4):
            events.append(msg(4, propose(r, i, b)))

    tick(commit - 1)
    tick(1)
    proposals(0)
    send(0, 0, bad=True)
    send(0, 0)
    send(0, 0)
    tick((params[0] or 3000) * 10**6)
    if seed % 4 == 0:
        quorum(0, 1, [nil, nil, nil])
        quorum(0, 2, [nil, nil, nil])
        tick((params[4] or 1000) * 10**6 - 1)
        tick(1)
        quorum(1, 1, [a, b, nil])
        tick(12 * S)
        send(1, 3)
        tick(12 * S)
        quorum(1, 2, [nil, a, b])
        tick(12 * S)
        quorum(2, 2, [a, a, a])
    elif seed % 4 == 1:
        quorum(4, 1, [nil, nil, nil])
        proposals(4)
        tick(12 * S)
        send(4, 3)
        quorum(4, 2, [a, b, nil])
        tick(15 * S)
        quorum(5, 2, [nil, nil, nil])
        tick(15 * S)
        quorum(6, 2, [b, b, b])
    elif seed % 4 == 2:
        for r in range(7):
            proposals(r)
            tick(20 * S)
            quorum(r, 1, [nil if r % 2 == 0 else a] * 3)
            tick(20 * S)
            quorum(r, 2, [nil] * 3)
            tick(20 * S)
    else:
        for _ in range(95):
            if rng.randrange(5) == 0:
                tick(rng.randrange(5 * S))
            else:
                send(
                    rng.randrange(6),
                    rng.randrange(4),
                    rng.randint(1, 2),
                    rng.choice([a, b, nil]),
                    rng.random() < 0.15,
                    rng.choice([b"x", b"y", b"z"]),
                )
    tick(30 * S)
    return (
        header
        + num(3, 1712000000)
        + msg(4, timeouts)
        + b"".join(msg(8, e) for e in events)
    )


def main():
    raw = b"".join(frame(history(i, e)) for i in range(24) for e in [0, 3])
    rust = check_output(["target/nodestore_oracle", "--observer"], input=raw)
    rt = check_output([exe, "consensus", "observer"], input=raw)
    counts = Counter()
    failures = []
    for i, (x, y) in enumerate(zip(frames(rust), frames(rt), strict=True)):
        for j, ((_, a), (_, b)) in enumerate(zip(fields(x), fields(y), strict=True)):
            counts[dict(fields(a))[2]] += 1
            if a != b:
                failures.append((i, j, dict(fields(a)), dict(fields(b))))
                break
    assert not failures, (len(failures), failures[:4])
    print(sum(counts.values()), "observer states matched", counts)


if __name__ == "__main__":
    main()
