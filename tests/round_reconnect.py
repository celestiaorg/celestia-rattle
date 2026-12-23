"""Restart the relay twice while all other validator processes stay online."""

from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from time import sleep

from commit_vectors import exe
from follow_peer import node
from live_votes import verify_commits
from participants import setup
from protocol import fields, frame, frames, msg, num, oracle


def run(path, enable):
    nodes, init, _, _ = setup(path, 4, enable)
    keys = sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    home, log = nodes[keys[0]]
    with ExitStack() as stack:

        def launch(port, height):
            proc, _ = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    f"--round-port={port}",
                    f"--home={path}",
                    "--block-ms=150",
                    f"--stop-height={height}",
                )
            )
            address = proc.stderr.readline().decode().strip()
            assert "@127.0.0.1:" in address, address
            return proc, address

        hub, relay = launch(0, 2)
        peers = []
        for key in keys[1:]:
            signer, journal = nodes[key]
            proc, _ = stack.enter_context(
                node(
                    journal,
                    init,
                    f"--validator={signer}",
                    f"--round-peer={relay}",
                    "--round-reconnect-ms=10000",
                    "--block-ms=150",
                    "--stop-height=7",
                )
            )
            peers.append(proc)
        for end in (4, 7):
            assert hub.wait(timeout=15) == 0, hub.stderr.read()
            sleep(0.6)
            assert all(p.poll() is None for p in peers)
            hub, again = launch(relay.rsplit(":", 1)[1], end)
            assert again == relay
        for proc in [hub, *peers]:
            assert proc.wait(timeout=15) == 0, proc.stderr.read()
    data = log.read_bytes()
    assert all(journal.read_bytes() == data for _, journal in nodes.values())
    assert (path / "config/peers/round").stat().st_mode & 0o777 == 0o600
    vals = [
        msg(1, sha256(k).digest()[:20]) + msg(2, msg(1, k)) + num(3, 2) for k in keys
    ]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
    rows = list(frames(data))[1:]
    assert len(rows) == 7
    verify_commits(rows, [committee] * 7, enable)
    batch = b""
    for row in rows:
        d = dict(fields(dict(fields(row))[7]))
        batch += frame(msg(1, d[1]) + msg(2, committee) + msg(3, d[2]))
    calls = frames(check_output(["target/nodestore_oracle"], input=batch))
    answers = oracle(
        frame(init)
        + b"".join(frame(p) + frame(f) + frame(msg(11)) for p, f in zip(calls, calls))
    )
    assert list(frames(check_output([exe, "observe-chain"], input=data))) == [
        r for _, r, _ in answers
    ]
    print("Two relay restarts, seven commits matched Rust, extensions", enable)


if __name__ == "__main__":
    for enable in (0, 2):
        with TemporaryDirectory() as tmp:
            run(Path(tmp), enable)
