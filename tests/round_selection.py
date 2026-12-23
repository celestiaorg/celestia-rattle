"""Replace the active relay with a cold standby from a pinned PEX seed."""

import signal
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from socket import socket
from subprocess import check_output
from tempfile import TemporaryDirectory

from commit_vectors import exe
from follow_peer import node, wait
from live_votes import verify_history
from participants import setup
from peer_exchange import seed
from protocol import fields, frames, msg, num


def run(path, enable, paused):
    nodes, init, _, _ = setup(path, 4, enable)
    chain = dict(fields(next(fields(init))[1]))[2]
    with ExitStack() as stack:
        relays = []
        for i in range(2):
            home = path / f"relay{i}"
            log = path / f"decisions{i}"
            check_output([exe, "validator-init", home, chain])
            state = (home / "state").read_bytes()
            proc, http = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    "--round-port=0",
                    "--block-ms=400",
                    "--stop-height=6",
                )
            )
            addr = proc.stderr.readline().decode().strip()
            assert "@127.0.0.1:" in addr, addr
            relays.append((addr, proc, http, log, home, state))

        first, second = sorted(relays)
        # Reverse seed order to exercise deterministic selection. Include
        # a stale address with an ID that sorts before both relays.
        stale = stack.enter_context(socket())
        stale.bind(("127.0.0.1", 0))
        book = "\n".join(
            ["0" * 40 + f"@127.0.0.1:{stale.getsockname()[1]}", second[0], first[0]]
        )
        addr = stack.enter_context(seed([exe, "peer-seed", chain, "0"], book.encode()))
        voters = []
        for home, log in nodes.values():
            proc, http = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    f"--round-peer=pex:{addr}",
                    "--round-reconnect-ms=10000",
                    "--round-timeout-ms=2200",
                    "--block-ms=400",
                    "--stop-height=6",
                )
            )
            voters.append((proc, http))
        wait(first[2], 2)
        for _, http in voters:
            wait(http, 2)
        if paused:
            first[1].send_signal(signal.SIGSTOP)
        else:
            first[1].kill()
            first[1].wait(timeout=5)
        assert second[1].wait(timeout=20) == 0, second[1].stderr.read()
        for proc, _ in voters:
            assert proc.wait(timeout=10) == 0, proc.stderr.read()
        if paused:
            assert first[1].poll() is None

    data = second[3].read_bytes()
    assert data.startswith(first[3].read_bytes())
    assert all(log.read_bytes() == data for _, log in nodes.values())
    for _, _, _, _, home, state in relays:
        assert (home / "state").read_bytes() == state
    rows = list(frames(data))[1:]
    assert len(rows) == 6
    keys = sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    vals = [
        msg(1, sha256(k).digest()[:20]) + msg(2, msg(1, k)) + num(3, 2) for k in keys
    ]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
    verify_history(init, rows, [committee] * 6, enable)
    print(
        "PEX switched to an empty relay, six decisions matched Rust, extensions",
        enable,
        "paused",
        paused,
    )


if __name__ == "__main__":
    for enable in (0, 2):
        for paused in (False, True):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), enable, paused)
