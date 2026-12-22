"""Keep a second node one block behind a live producer across restarts."""

import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import PIPE, Popen, check_output
from time import monotonic, sleep

from broadcast_commit import rpc
from observer_stream import exchange, receive
from protocol import frame, frames
from solo import check, exe


@contextmanager
def node(log, genesis, *args):
    with Popen(
        [exe, "observe-http", "0", log, *args],
        stdin=PIPE,
        stdout=PIPE,
        stderr=PIPE,
        bufsize=0,
    ) as proc:
        try:
            proc.stdin.write(frame(genesis))
            addr = proc.stderr.readline().strip().decode()
            assert addr.startswith("127.0.0.1:"), addr
            yield proc, (addr,)
        finally:
            proc.kill()


def wait(addr, expected):
    deadline = monotonic() + 12
    while True:
        reply = json.loads(rpc(addr, None, "/abci_info"))["result"]["response"]
        h = int(reply.get("last_block_height", 0))
        if h == expected:
            return
        assert h < expected and monotonic() < deadline, (expected, reply)
        sleep(0.05)


def follow(path):
    genesis, *rows = frames((path / "log").read_bytes())
    log = path / "replica"
    with node(path / "source", genesis, "--sync-port=0") as (producer, origin):
        remote = producer.stderr.readline().strip().decode()

        receive(producer)
        for start, end in [(0, 3), (3, 6)]:
            with node(log, genesis, f"--follow={remote}") as (_, peer):
                wait(peer, max(0, start - 1))
                for i in range(start, end):
                    exchange(producer, rows[i], 3)
                    wait(peer, i)
                    if i:
                        for method in ("block", "block_results", "commit"):
                            uri = f"/{method}?height={i}"
                            want = rpc(origin, None, uri)
                            assert "result" in json.loads(want), want[:100]
                            if method == "commit":
                                # Only the producer has stored the child at i + 1.
                                assert json.loads(want)["result"]["canonical"]
                                want = want.replace(
                                    b'"canonical":true', b'"canonical":false'
                                )
                            assert rpc(peer, None, uri) == want, method
                assert len(list(frames(log.read_bytes()))) == end
        expected = b"".join(map(frame, [genesis] + rows[:-1]))
        assert check_output(
            [exe, "observe-store"], input=log.read_bytes()
        ) == check_output([exe, "observe-store"], input=expected)
        print(
            "Continuously followed five commits, matching 15 RPC results and all stores after restart"
        )


if __name__ == "__main__":
    for activate in (0, 2):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            check(path, activate)
            follow(path)
