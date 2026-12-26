"""Serve committed state while the ABCI socket continues to execute blocks."""

import socket
from contextlib import contextmanager
from pathlib import Path
from subprocess import PIPE, Popen, run
from tempfile import TemporaryDirectory
from time import sleep

from commit_vectors import exe
from protocol import fields, frame, msg, oracle, read_uint
from signed_redelegation import history
from snapshots import serve


@contextmanager
def node(home, chain):
    with Popen(
        [
            exe,
            "abci-signed-snapshots-tcp",
            chain,
            "0",
            home / "wal",
            "--snapshot-port=0",
            "--snapshot-interval=1",
            "--snapshot-keep-recent=2",
            f"--home={home}",
        ],
        stdout=PIPE,
        stderr=PIPE,
    ) as proc:
        try:
            line = proc.stdout.readline().decode().strip()
            assert line, proc.stderr.read()
            host, port = line.split(":")
            peer = proc.stderr.readline().decode().strip()
            assert "@127.0.0.1:" in peer, peer
            with (
                socket.create_connection((host, int(port)), timeout=10) as sock,
                sock.makefile("rb") as stream,
            ):

                def exchange(raw):
                    sock.sendall(frame(raw))
                    n = read_uint(ord(stream.read(1)) for _ in range(10))
                    return stream.read(n)

                yield peer, exchange
        finally:
            proc.terminate()
            proc.wait(timeout=10)


def check(net, home):
    requests = history(net)[:11]
    chain = dict(fields(next(fields(requests[0]))[1]))[2].decode()
    replies = [a for _, a, _ in oracle(b"".join(map(frame, requests)))]

    def published(h):
        """A snapshot appears some time after the commit."""
        path = home / f"data/snapshots/{h}/3/metadata"
        while not path.exists():
            sleep(0.01)
        sleep(0.1)

    def fetch(peer, h, ok=True):
        if ok:
            published(h)
        app_hash = dict(fields(next(fields(replies[2 * h - 1]))[1]))[5]
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "restored"
            result = run(
                [exe, "snapshot-fetch", chain, peer, str(h), app_hash.hex(), dest],
                capture_output=True,
                check=False,
                timeout=20,
            )
            assert result.returncode == (0 if ok else 2), result.stderr
            if not ok:
                assert not dest.exists()
                return
            start = 2 * h + 1
            assert serve(chain, requests[start:], dest) == replies[start:]

    with node(home, chain) as (peer, exchange):
        for i in range(6):
            assert exchange(requests[i]) == replies[i]
        # Height three is finalized, but the commit is still outstanding.
        published(2)
        fetch(peer, 3, False)
        fetch(peer, 2)
        assert exchange(requests[6]) == replies[6]
        fetch(peer, 3)
        fetch(peer, 2)
        assert len(list(fields(next(fields(exchange(msg(12))))[1]))) == 2
    with node(home, chain) as (peer, exchange):
        fetch(peer, 2)
        for i in (7, 8):
            assert exchange(requests[i]) == replies[i]
        fetch(peer, 3)
        fetch(peer, 4)
        assert [
            dict(fields(v))[1] for _, v in fields(next(fields(exchange(msg(12))))[1])
        ] == [4, 3]
    print(net, "live commit boundary, retention and restart matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        with TemporaryDirectory() as tmp:
            check(net, Path(tmp))
