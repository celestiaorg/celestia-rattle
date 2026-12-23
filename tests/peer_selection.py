"""Switch block peers while retaining the unexecuted child across disconnect."""

import json
from pathlib import Path
from subprocess import check_output, run
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from broadcast_commit import rpc
from follow_peer import node, wait
from observer_stream import exchange, receive
from peer_exchange import seed
from protocol import fields, frame, frames
from solo import check, exe


def test(path, disconnect):
    genesis, *rows = frames((path / "log").read_bytes())
    chain = dict(fields(next(fields(genesis))[1]))[2]
    log = path / "replica"
    with (
        node(path / "first", genesis, "--sync-port=0") as (first, _),
        node(path / "other", genesis, "--sync-port=0") as (second, _),
    ):
        ahead = first.stderr.readline().strip()
        behind = second.stderr.readline().strip()
        receive(first)
        receive(second)
        for r in rows[:4]:
            exchange(first, r, 3)
        for r in rows[:2]:
            exchange(second, r, 3)
        book = b"\n".join([b"0" * 40 + b"@" + ahead.split(b"@")[1], behind, ahead])
        with seed([exe, "peer-seed", chain, "0"], book) as relay:
            source = "pex:" + relay
            cmd = [exe, "sync-fetch", source]
            assert check_output(
                [*cmd, "3"], input=frame(genesis), timeout=15
            ) == check_output([exe, "sync-fetch", ahead, "3"], input=frame(genesis))
            invalid = run(
                [*cmd, "4"],
                input=frame(genesis),
                timeout=15,
                capture_output=True,
                check=False,
            )
            assert invalid.returncode == 2 and not invalid.stdout
            with node(log, genesis, f"--follow={source}") as (_, peer):
                wait(peer, 3)

                def connected(addr):
                    net = json.loads(rpc(peer, None, "/net_info"))["result"]
                    return [p["node_info"]["id"] for p in net["peers"]] == [
                        addr.decode().split("@")[0]
                    ]

                assert connected(ahead)
                if disconnect:
                    first.kill()
                    deadline = monotonic() + 10
                    while not connected(behind):
                        assert monotonic() < deadline
                        sleep(0.1)
                    for r in rows[2:]:
                        exchange(second, r, 3)
                else:
                    for r in rows[2:5]:
                        exchange(second, r, 3)
                    wait(peer, 4)
                    assert connected(behind)
                    for r in rows[4:]:
                        exchange(first, r, 3)
                wait(peer, 5)
                assert connected(behind if disconnect else ahead)
    expected = b"".join(map(frame, [genesis] + rows[:-1]))
    assert check_output([exe, "observe-store"], input=log.read_bytes()) == check_output(
        [exe, "observe-store"], input=expected
    )
    print("Switched block peers and matched all stores, disconnect", disconnect)


if __name__ == "__main__":
    for activation in (0, 2):
        for disconnect in (True, False):
            with TemporaryDirectory() as tmp:
                path = Path(tmp)
                check(path, activation)
                test(path, disconnect)
