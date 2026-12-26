"""Serve live observer snapshots over MConnection, prune and restart."""

from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
from time import sleep

from follow_peer import node
from observer_stream import exchange, receive
from protocol import fields, frame, frames, msg
from snapshots import serve
from solo import check, exe


def test(path, disk):
    genesis, *rows = frames((path / "log").read_bytes())
    chain = dict(fields(next(fields(genesis))[1]))[2].decode()
    args = ["--snapshot-port=0", "--snapshot-interval=2", "--snapshot-keep-recent=2"]
    if disk:
        args.append(f"--home={path}")
    log = path / "serving"
    hashes = {}
    args += ["--sync-port=0", "--cat-port=0"]
    previous = None

    def listeners(proc):
        nonlocal previous
        addresses = [proc.stderr.readline().strip().decode() for _ in range(3)]
        assert all("@127.0.0.1:" in addr for addr in addresses), addresses
        ids = [addr.split("@")[0] for addr in addresses]
        assert len(set(ids)) == 3
        if previous:
            assert all((a == b) == disk for a, b in zip(ids, previous))
        previous = ids
        return addresses[1]

    def fetch(peer, h, label):
        # A snapshot on the disk appears some time after the commit.
        while disk and not (path / f"data/snapshots/{h}/3/metadata").exists():
            sleep(0.01)
        sleep(0.1)
        journal = path / label
        run(
            [exe, "snapshot-fetch", chain, peer, str(h), hashes[h].hex(), journal],
            timeout=15,
            check=True,
        )
        info = dict(fields(next(fields(serve(chain, [msg(3)], journal)[0]))[1]))
        assert info[4] == h and info[5] == hashes[h]

    for start, end in ((0, 4), (4, 6), (6, 6)):
        with node(log, genesis, *args) as (proc, _):
            peer = listeners(proc)
            assert "@127.0.0.1:" in peer, peer
            receive(proc)
            if start:
                fetch(peer, start - 2, f"before-{start}")
            for h in range(start + 1, end + 1):
                _, result, _ = exchange(proc, rows[h - 1], 3)
                hashes[h] = dict(fields(next(fields(result))[1]))[5]
                if h % 2 == 0:
                    fetch(peer, h, f"latest-{h}")
            if disk:
                base = path / "data" / "snapshots"
                assert sorted(
                    int(p.name)
                    for p in base.iterdir()
                    if (p / "3" / "metadata").exists()
                ) == [end - 2, end]
    if disk:
        args[2] = "--snapshot-keep-recent=1"
        with node(log, genesis, *args) as (proc, _):
            peer = listeners(proc)
            receive(proc)
            fetch(peer, 6, "reduced")
            assert not (base / "4" / "3" / "metadata").exists()
        keys = path / "config" / "peers"
        for role in ("blocks", "snapshots", "cat"):
            key = keys / role
            assert key.stat().st_mode & 0o777 == 0o600
            assert key.stat().st_size == 64
        key = keys / "blocks"
        original = key.read_bytes()
        for invalid in (original[:-1], original[:32] + bytes(32)):
            key.write_bytes(invalid)
            failure = run(
                [exe, "observe-http", "0", log, *args],
                input=frame(genesis),
                capture_output=True,
                timeout=10,
            )
            assert failure.returncode == 2 and b"peer key" in failure.stderr, (
                failure.stderr
            )
            assert key.read_bytes() == invalid
    print("Observer snapshots matched at 2, 4, 6 through restart, disk", disk)


if __name__ == "__main__":
    for activation in (0, 2):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            check(path, activation)
            test(path, bool(activation))
