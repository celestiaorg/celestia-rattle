"""Persist scheduled SDK snapshots and reopen them after a change of policy."""

import os
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from zlib import decompress

from protocol import fields, frame, frames, msg
from signed_check import TARGET
from signed_redelegation import history
from snapshot_schedule import load
from snapshots import plain


def run(net):
    data = history(net)[:17]
    chain = dict(fields(next(fields(data[0]))[1]))[2].decode()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        home = root / "rattle"
        rust = root / "rust"
        journal = root / "wal"

        def ref(qs, step, keep, base=rust):
            raw = b"".join(map(frame, qs))
            command = [
                TARGET / "oracle",
                "--sync-chain=" + chain,
                f"--snapshot-interval={step}",
                f"--snapshot-keep-recent={keep}",
            ]
            stream = iter(
                frames(
                    check_output(
                        command,
                        input=raw,
                        env=dict(os.environ, ORACLE_SNAPSHOT_HOME=base),
                    )
                )
            )
            return [a for q, a, d in zip(stream, stream, stream)]

        def actual(qs, step, keep, base=home):
            raw = b"".join(map(frame, qs))
            command = [
                TARGET / "celestia-signed",
                "abci-signed-snapshots",
                chain,
                journal,
                f"--home={base}",
                f"--snapshot-interval={step}",
                f"--snapshot-keep-recent={keep}",
            ]
            return list(frames(check_output(command, input=raw)))

        probes = [msg(12)] + [load(i) for i in range(1, 9)]
        for requests, step, keep in [
            (data[:9], 2, 2),
            (probes, 0, 2),
            (data[9:] + probes, 3, 2),
            (probes, 1, 0),
        ]:
            expected = ref(requests, step, keep)
            got = actual(requests, step, keep)
            diff = [
                i
                for i, (a, b) in enumerate(zip(expected, got, strict=True))
                if plain(a) != plain(b)
            ]
            assert not diff, (net, step, diff)
        dirname = Path("data/snapshots")
        # Both readers can use the other's files without running a new commit.
        assert actual(probes, 0, 2, rust) == expected
        assert ref(probes, 0, 2, home) == got
        assert not (home / dirname / "2/3/metadata").exists()
        for h in (4, 6):
            path = dirname / str(h) / "3/0"
            a, b = (decompress((base / path).read_bytes()) for base in (home, rust))
            assert a == b
        # Invalid files do not prevent recovery of another committed snapshot.
        (home / dirname / "4/3/0").write_bytes(b"truncated")
        assert actual([load(4), load(6)], 0, 2) == [msg(15), got[6]]
        print(net, "retention, reopen, cross-reader checks and damaged chunk matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
