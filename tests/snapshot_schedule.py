"""Compare retained format-3 snapshots and commit retention to celestia-rs."""

import os
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from protocol import fields, frame, frames, msg, num
from signed_check import TARGET
from signed_redelegation import history
from snapshots import plain


def load(h, chunk=0):
    return msg(14, num(1, h) + num(2, 3) + num(3, chunk))


def run(net, interval, keep, retain, blocks=8):
    data = history(net)[: 2 * blocks + 1]
    chain = dict(fields(next(fields(data[0]))[1]))[2].decode()
    flags = [
        f"--snapshot-interval={interval}",
        f"--snapshot-keep-recent={keep}",
        f"--min-retain-blocks={retain}",
    ]
    items = []
    for req in data:
        items.append(req)
        if next(fields(req))[0] == 11:
            items.extend([load(2), msg(12), load(4, 1)])
    probes = [msg(12)] + [load(i) for i in range(1, blocks + 2)]
    items += probes
    raw = b"".join(map(frame, items))
    with TemporaryDirectory() as tmp:
        journal = Path(tmp) / "app.journal"
        rust = check_output(
            [TARGET / "oracle", "--sync-chain=" + chain, *flags],
            input=raw,
            env=dict(os.environ, ORACLE_SNAPSHOT_HOME=tmp),
        )
        it = iter(frames(rust))
        expected = [r for _, r, _ in zip(it, it, it)]
        cmd = [
            TARGET / "celestia-signed",
            "abci-signed-snapshots",
            chain,
            journal,
            *flags,
        ]
        got = list(frames(check_output(cmd, input=raw)))
        for i, (x, y) in enumerate(zip(expected, got, strict=True)):
            same = plain(x) == plain(y)
            assert same, (net, flags, i, len(x), len(y), x[:70], y[:70])
        replay = list(frames(check_output(cmd, input=b"".join(map(frame, probes)))))
        assert replay == got[-len(probes) :]
    print(
        net,
        interval,
        keep,
        retain,
        len(items),
        "replies and",
        len(probes),
        "reopened queries",
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for args in [(2, 2, 1), (2, 0, 3), (3, 1, 5), (0, 2, 0)]:
            run(net, *args)

    run("v9-upgrade", 5, 0, 8, 40)
    run("v9-upgrade", 5, 2, 4, 25)
