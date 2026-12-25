"""A mesh keeps quorum, then admits a returning signer between heights."""

from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output

from apply_chain import exe
from follow_peer import node, wait
from live_votes import verify_history
from signer_wal import records as wal_records
from mesh_roster import roster
from participants import setup
from protocol import fields, frame, frames, msg, num


def run(path, enable, ring, dial):
    nodes, init, _, _ = setup(path, 4, enable)
    endpoints = roster(path / "mesh", list(nodes.values()), ring=ring)

    def identity(k):
        return check_output([exe, "round-id", nodes[k][0]])

    offline = (max if dial else min)(nodes, key=identity)
    active = [k for k in nodes if k != offline]
    with ExitStack() as stack:

        def start(key, end):
            home, log = nodes[key]
            return stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    "--consensus-wal=on",
                    *endpoints[home],
                    "--round-reconnect-ms=5000",
                    "--block-ms=350",
                    f"--stop-height={end}",
                )
            )

        peers = [start(k, 8) for k in active]
        old, _ = start(offline, 2)
        assert old.wait(timeout=18) == 0, old.stderr.read()
        wait(peers[0][1], 4)
        assert all(p.poll() is None for p, _ in peers)
        peers.append(start(offline, 8))
        codes = [p.wait(timeout=20) for p, _ in peers]
        assert codes == [0] * 4, [p.stderr.read() for p, _ in peers]
    logs = [log.read_bytes() for _, log in nodes.values()]
    assert logs.count(logs[0]) == 4
    rows = list(frames(logs[0]))[1:]
    assert len(rows) == 8
    vals = [
        msg(1, sha256(k).digest()[:20]) + msg(2, msg(1, k)) + num(3, 2)
        for k in sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    ]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
    counts = []
    for row in rows:
        commit = dict(fields(dict(fields(row))[7]))[2]
        counts.append(sum(dict(fields(v))[1] == 2 for k, v in fields(commit) if k == 4))
    assert counts[:4] == [4, 4, 3, 3] and counts[-1] == 4, counts
    verify_history(init, rows, [committee] * 8, enable)
    for k, (home, log) in nodes.items():
        wal = (home / "consensus.wal").read_bytes()
        assert (
            check_output(["target/nodestore_oracle", "--wal-roundtrip"], input=wal)
            == wal
        )
        # Reopening must accept consecutive markers without local votes
        # while a validator was catching up. No repair should be necessary.
        check_output(
            [exe, "observe-stream", log, f"--validator={home}", "--consensus-wal=on"],
            input=frame(init),
        )
        assert (home / "consensus.wal").read_bytes() == wal
        signed = set()
        markers = []
        for entry in wal_records(wal):
            envelope = dict(fields(dict(fields(entry[8:]))[2]))
            if 4 in envelope:
                markers.append(dict(fields(envelope[4])).get(1, 0))
                continue
            packet = dict(fields(envelope[2]))[1]
            _, body = next(fields(packet))
            signed.add(dict(fields(dict(fields(body))[1]))[2])
        assert markers == list(range(9))
        assert 8 in signed
        if k == offline:
            assert signed.isdisjoint({3, 4})
    print(
        "ring" if ring else "full",
        "dial" if dial else "accept",
        enable,
        counts,
        "matched Rust",
    )


def mismatch(path):
    nodes, init, _, _ = setup(path, 2, 0)
    endpoints = roster(path / "mesh", list(nodes.values()))
    with ExitStack() as stack:
        peers = []
        for i, (home, log) in enumerate(nodes.values()):
            args = ["--round-reconnect-ms=5000"] if i else []
            proc, _ = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    *endpoints[home],
                    *args,
                    "--stop-height=1",
                )
            )
            peers.append(proc)
        for p in peers:
            assert p.wait(timeout=12) != 0
            err = p.stderr.read()
            assert b"incompatible mesh channels" in err, err
    for _, log in nodes.values():
        assert list(frames(log.read_bytes())) == [init]
    print("Mixed mesh repair settings rejected before voting")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        mismatch(Path(tmp))
    for enable in (0, 2):
        for ring in (False, True):
            for dial in (False, True):
                with TemporaryDirectory() as tmp:
                    run(Path(tmp), enable, ring, dial)
