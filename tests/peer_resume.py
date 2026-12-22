"""Catch up in stages, then restart without the remote validator."""

from pathlib import Path
from subprocess import PIPE, Popen, check_output, run
from tempfile import TemporaryDirectory
from solo import check, exe
from protocol import fields, frame, frames
from peer_link import rust_reactor


def sync(path, peer, goal, init):
    cmd = [exe, "observe-stream", path, f"--sync-from={peer}/{goal}"]
    return check_output(cmd, input=init, timeout=30)


def resume(path):
    wire = (path / "log").read_bytes()
    genesis, *rows = frames(wire)
    init = frame(genesis)
    export = check_output([exe, "observe-store"], input=wire)
    blocks = next(frames(export))
    archive = path / "blocks"
    archive.write_bytes(blocks)
    log = path / "observer"
    with Popen([exe, "sync-listen", archive, "0"], stdout=PIPE) as server:
        try:
            peer = server.stdout.readline().strip().decode()
            reply = sync(log, peer, 2, init)
            assert len(list(frames(reply))) == 1
            prefix = log.read_bytes()
            assert len(list(frames(prefix))) == 3
            failed = run(
                [exe, "observe-stream", log, f"--sync-from={peer}/6"],
                input=init,
                capture_output=True,
            )
            assert failed.returncode == 2 and log.read_bytes() == prefix
            assert sync(log, peer, 5, init) == reply
            assert log.read_bytes().startswith(prefix)
            expected = check_output([exe, "sync-fetch", peer, "5"], input=init)
            actual = check_output([exe, "observe-store"], input=log.read_bytes())
            assert list(frames(actual))[:2] == list(frames(expected))
        finally:
            server.kill()
    chain = dict(fields(next(fields(genesis))[1]))[2]
    with rust_reactor(chain, export) as remote:
        assert (
            check_output([exe, "sync-fetch", remote, "5"], input=init, timeout=30)
            == expected
        )
    saved = log.read_bytes()
    assert sync(log, peer, 5, init) == reply and log.read_bytes() == saved
    check_output([exe, "observe-stream", log], input=init + frame(rows[-1]))
    assert check_output([exe, "observe-chain"], input=log.read_bytes()) == check_output(
        [exe, "observe-chain"], input=wire
    )
    print(
        "Observer resumed twice, matched both databases and accepted the next signed block"
    )


if __name__ == "__main__":
    for activation in (0, 2):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            check(path, activation)
            resume(path)
