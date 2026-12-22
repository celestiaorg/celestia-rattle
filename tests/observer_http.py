"""Compare live commit events to celestia-rs BlockEventPublisher."""

import json
from contextlib import ExitStack, closing
from http.client import HTTPConnection
from pathlib import Path
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory

from apply_chain import synthetic
from commit_vectors import exe
from observer_stream import exchange
from protocol import frames
from rpc_websocket import frame, read, session


def query(peer, method, params):
    c, f = peer
    c.sendall(frame(json.dumps(dict(id=42, method=method, params=params)).encode()))
    op, raw = read(f)
    assert op == 1
    return json.loads(raw)["result"]


def live(init, traces, actual, stored):
    genesis, *results = frames(actual)
    expressions = [
        "tm.event EXISTS",
        "tm EXISTS",
        "tx.height=02.0",
        "transfer.amount >= 1200 AND tm.event='Tx'",
        "transfer.amount=1200",
        "tx.height > 4 AND tx.height > 1",
        "tx.height CONTAINS '3'",
        "tm.event='Tx' AND tx.height >= 3",
        "tm.event='NewBlockHeader'",
        "tm.event='Tx' AND tx.height=2",
    ]
    expected = []
    for expr in expressions:
        raw = check_output(["target/rpc_oracle", "--events", expr], input=stored)
        expected.append([list(frames(block)) for block in frames(raw)])
    assert sum(map(len, expected[0])) == 4 * len(traces) + 3
    assert all(sum(map(len,blocks)) for blocks in expected)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "log"
        count = 0
        for lo, hi in [(0, 3), (3, 6)]:
            with Popen(
                [exe, "observe-http", "0", path],
                stdin=PIPE,
                stdout=PIPE,
                stderr=PIPE,
                bufsize=0,
            ) as proc:
                try:
                    assert exchange(proc, init) == [genesis]
                    host, port = proc.stderr.readline().strip().decode().split(":")
                    addr = (host, int(port))
                    with ExitStack() as stack:
                        peers = [
                            stack.enter_context(session(addr)) for _ in expressions
                        ]
                        for peer, expr in zip(peers, expressions):
                            assert query(peer, "subscribe", [expr]) == {}
                        for i in range(lo, hi):
                            replies = exchange(proc, next(frames(traces[i])), 3)
                            assert replies == results[3 * i : 3 * i + 3]
                            for peer, blocks in zip(peers, expected):
                                for want in blocks[i]:
                                    op, got = read(peer[1])
                                    pos = next(
                                        (
                                            j
                                            for j, (a, b) in enumerate(zip(got, want))
                                            if a != b
                                        ),
                                        min(len(got), len(want)),
                                    )
                                    assert op == 1 and got == want, (
                                        i,
                                        pos,
                                        got[pos : pos + 130],
                                        want[pos : pos + 130],
                                    )
                                    count += 1
                                # Reading Info is also a barrier for unexpected extra events.
                                tip = query(peer, "abci_info", {})["response"]
                                assert int(tip["last_block_height"]) == i + 1
                            with closing(HTTPConnection(*addr, timeout=5)) as conn:
                                conn.request("GET", "/abci_info")
                                assert (
                                    json.loads(conn.getresponse().read())["result"][
                                        "response"
                                    ]
                                    == tip
                                )
                finally:
                    proc.kill()
        print(count, "live events matched through restart")


if __name__ == "__main__":
    synthetic(2, observe=live)
