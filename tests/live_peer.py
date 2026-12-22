"""Check a growing block store via celestia-rs and a second observer."""

from pathlib import Path
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory
from peer_resume import check, sync, exe
from observer_stream import exchange
from protocol import fields, frame, frames, msg, num


def live(path):
    genesis, *rows = frames((path / "log").read_bytes())
    chain = dict(fields(next(fields(genesis))[1]))[2]
    log = path / "live"
    follower = path / "follower"
    with Popen(
        [exe, "observe-http", "0", log, "--sync-port=0"],
        stdin=PIPE,
        stdout=PIPE,
        stderr=PIPE,
        bufsize=0,
    ) as server:
        try:
            [reply] = exchange(server, genesis)
            assert server.stderr.readline().startswith(b"127.0.0.1:")
            peer = server.stderr.readline().strip().decode()
            assert "@127.0.0.1:" in peer, peer
            for h in range(len(rows) + 1):
                if h:
                    exchange(server, rows[h - 1], 3)
                requests = frame(msg(4)) + frame(msg(1, num(1, h + 1)))
                want = frame(msg(5, num(1, h) + num(2, 1) if h else b"")) + frame(
                    msg(2, num(1, h + 1))
                )
                if h:
                    requests += frame(msg(1, num(1, h)))
                    archive = next(
                        frames(
                            check_output([exe, "observe-store"], input=log.read_bytes())
                        )
                    )
                    want = check_output(
                        [exe, "sync-serve"], input=frame(archive) + requests
                    )
                assert (
                    check_output(
                        ["target/peer_oracle", chain, peer], input=requests, timeout=20
                    )
                    == want
                )
                if h in (3, 6):
                    assert sync(follower, peer, h - 1, frame(genesis)) == frame(reply)
                    prefix = b"".join(map(frame, [genesis] + rows[: h - 1]))
                    for mode in ("observe-store", "observe-chain"):
                        assert check_output(
                            [exe, mode], input=follower.read_bytes()
                        ) == check_output([exe, mode], input=prefix)
            print(
                "Live heights 0 through 6 matched offline storage, Rust peer and follower"
            )
        finally:
            server.kill()


if __name__ == "__main__":
    for activation in (0, 2):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            check(path, activation)
            live(path)
