"""Exchange snapshots with Rust peers and execute the next blocks after restart."""

import sys
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from commit_vectors import exe
from peer_exchange import RUST, seed
from protocol import fields, frame, msg, num, oracle
from signed_replay import ROOT
from snapshots import serve, snapshot
from standalone import NETWORKS


def check(net, path):
    history = [
        (r, a)
        for r, a, _ in oracle((ROOT / net / "abci.rec").read_bytes(), True)
        if next(fields(r))[0] in (5, 20, 11)
    ]
    chain = dict(fields(next(fields(history[0][0]))[1]))[2].decode()
    h = 3
    prefix = history[: 2 * h + 1]
    tail = history[len(prefix) : len(prefix) + 6]
    root = dict(fields(next(fields(prefix[-2][1]))[1]))[5]
    pos = num(1, h) + num(2, 3)
    source = path / "source"
    replies = serve(chain, [q for q, _ in prefix] + [msg(12), msg(14, pos)], source)
    assert replies[:-2] == [a for _, a in prefix]
    meta, chunk = [dict(fields(next(fields(r))[1]))[1] for r in replies[-2:]]
    assert snapshot(h, [chunk]) == meta

    def fetch(peer, output, trust=root, ok=True):
        result = run(
            [exe, "snapshot-fetch", chain, peer, str(h), trust.hex(), output],
            capture_output=True,
            timeout=20,
            check=False,
        )
        assert result.returncode == (0 if ok else 2), result.stderr
        if ok:
            info = serve(chain, [msg(3)], output)[0]
            restored = dict(fields(next(fields(info))[1]))
            assert (restored[4], restored[5]) == (h, root)
            assert serve(chain, [q for q, _ in tail], output) == [a for _, a in tail]

    with seed([exe, "snapshot-listen", chain, source, "0"], b"") as peer:
        missing = pos + num(3, 1)
        packets = [
            msg(1),
            msg(2, meta),
            msg(3, missing),
            msg(4, missing + num(5, 1)),
            msg(3, pos),
            msg(4, pos + msg(4, chunk)),
        ]
        run(
            [RUST, chain, peer, "snapshot"],
            input=b"".join(map(frame, packets)),
            timeout=20,
            check=True,
        )
        out = path / "download"
        fetch(peer, out, bytes(32), False)
        assert not out.exists()
        fetch(peer, out)
        saved = out.read_bytes()
        fetch(peer, out, ok=False)
        assert out.read_bytes() == saved

    if len(tail) >= 2:
        assert serve(chain, [q for q, _ in tail[:2]], source) == [
            a for _, a in tail[:2]
        ]
        with seed([exe, "snapshot-listen", chain, source, "0", "3"], b"") as peer:
            fetch(peer, path / "historical")
    # Retry the middle chunk, then restore from three independently
    # verified ranges of the same format-3 zlib stream.
    chunks = [chunk[:11], chunk[11:42], chunk[42:]]
    for corrupt in (False, True):
        packets = [
            msg(1),
            msg(2, snapshot(h + 1, chunks)),
            msg(2, snapshot(h, chunks)),
            msg(2, snapshot(h - 1, chunks)),
        ]
        for i, data in enumerate(chunks):
            request = pos + (num(3, i) if i else b"")
            if i == 1:
                packets.extend(
                    [msg(3, request), msg(4, request + msg(4, b"bad"))]
                    * (3 if corrupt else 1)
                )
                if corrupt:
                    break
            packets.extend([msg(3, request), msg(4, request + msg(4, data))])
        out = path / ("bad" if corrupt else "rust")
        with seed(
            [RUST, chain, "serve", "snapshot"], b"".join(map(frame, packets))
        ) as peer:
            fetch(peer, out, ok=not corrupt)
        if corrupt:
            assert not out.exists()
    print(net, "snapshot transfer, retry, hash check and post-restore ABCI matched")


if __name__ == "__main__":
    for net in (
        NETWORKS if "--all" in sys.argv else ("empty", "v9-empty", "staking", "ibc")
    ):
        with TemporaryDirectory() as tmp:
            check(net, Path(tmp))
