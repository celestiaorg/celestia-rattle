"""Compare format-3 negotiation, retries and completion with the Rust ABCI app."""

import os
from subprocess import check_output
from tempfile import TemporaryDirectory

from protocol import fields, frame, frames, msg, num
from signed_check import TARGET
from signed_redelegation import history
from snapshots import serve, snapshot


def run(net):
    init, first, commit, second = history(net)[:4]
    chain = dict(fields(next(fields(init))[1]))[2].decode()
    version = 9 if net.startswith("v9") else 10
    source = serve(chain, [init, first, commit, msg(14, num(1, 1) + num(2, 3))])
    root = dict(fields(next(fields(source[1]))[1]))[5]
    data = dict(fields(next(fields(source[3]))[1]))[1]
    parts = [data[:24], data[24:48], data[48:]]
    meta = snapshot(1, parts)

    def offer(m):
        return msg(13, msg(1, m) + msg(2, root) + num(3, version))

    def chunk(i, c, sender=b""):
        return msg(15, num(1, i) + msg(2, c) + msg(3, sender))

    qs = [
        msg(13),
        offer(b""),
        offer(num(2, 1)),
        offer(num(2, 1) + msg(5, b"\xff")),
        offer(meta + num(3, 4)),
        chunk(0, b"none"),
        offer(meta),
        chunk(1, parts[1], b"wrong-order"),
        chunk(0, b"bad"),
        chunk(0, parts[0]),
        chunk(0, parts[0], b"duplicate"),
        offer(meta),
        chunk(0, parts[0]),
        chunk(1, b"broken", b"peer"),
        chunk(99, parts[1]),
        chunk(2, parts[2]),
        msg(3),
        second,
        commit,
        msg(3),
    ]
    with TemporaryDirectory() as tmp:
        encoded = check_output(
            [TARGET / "oracle", "--sync-chain=" + chain, "--snapshot-interval=10"],
            input=b"".join(map(frame, qs)),
            env=dict(os.environ, ORACLE_SNAPSHOT_HOME=tmp),
        )
    it = iter(frames(encoded))
    expected = [r for _, r, _ in zip(it, it, it)]
    actual = serve(chain, qs)
    diff = [
        (i, a[:50], b[:50])
        for i, (a, b) in enumerate(zip(expected, actual, strict=True))
        if a != b
    ]
    print(net, len(qs), len(diff))
    assert not diff, diff[:8]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
