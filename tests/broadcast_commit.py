"""Check asynchronous admission and execution on the same live ABCI state."""

import json
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from subprocess import PIPE, Popen, check_output
from time import monotonic, sleep

import rpc_websocket as ws
from apply_chain import synthetic
from commit_vectors import exe
from observer_stream import exchange
from protocol import fields, frame, frames


def rpc(addr, body, uri="/"):
    with closing(HTTPConnection(*addr, timeout=15)) as conn:
        conn.request("POST" if body else "GET", uri, body)
        return conn.getresponse().read()


def call(tx):
    return json.dumps(
        {"id": 42, "method": "broadcast_tx_commit", "params": [b64encode(tx).decode()]}
    ).encode()


def expected(init, stored):
    commands = [b"\0" + init]
    blocks = iter(frames(check_output(["target/nodestore_oracle"], input=stored)))
    checks = []
    for h, raw in enumerate(frames(stored), 1):
        record = dict(fields(raw))
        block = dict(fields(record[1]))
        txs = [v for k, v in fields(block[2]) if k == 1]
        results = [v for k, v in fields(record[8]) if k == 2]
        if h == 2:
            checks.append((0, b"bad", len(commands), b""))
            commands.append(b"\1bad")
        for tx, result in zip(txs, results, strict=True):
            checks.append((h, tx, len(commands), result))
            commands.append(b"\1" + tx)
        commands.extend([b"\0" + next(blocks), b"\0" + next(blocks), b"\0\x5a\0"])
    replies = list(
        frames(
            check_output(
                ["target/mempool_oracle"], input=b"".join(map(frame, commands))
            )
        )
    )
    out = {}
    for h, tx, i, result in checks:
        want = check_output(
            ["target/rpc_oracle", "--broadcast", "-1" if h == 5 else "42", str(h)],
            input=frame(replies[i]) + frame(result) + tx,
        )
        out[h] = (tx, want)
    return out


def live(init, traces, actual, stored):
    wants = expected(init, stored)
    genesis, *results = frames(actual)
    # A timeout ends only this wait. The transaction remains available
    # for a subsequent proposal and can still be committed normally.
    with Popen(
        [exe, "observe-http", "0"], stdin=PIPE, stdout=PIPE, stderr=PIPE, bufsize=0
    ) as proc:
        try:
            assert exchange(proc, init) == [genesis]
            host, port = proc.stderr.readline().strip().decode().split(":")
            addr = (host, int(port))
            assert exchange(proc, next(frames(traces[0])), 3) == results[:3]
            started = monotonic()
            timeout = json.loads(rpc(addr, call(wants[2][0])))
            assert monotonic() - started >= 9.9
            assert (
                timeout["error"]["data"]
                == "timed out waiting for tx to be included in a block"
            )
            assert (
                json.loads(rpc(addr, None, "/num_unconfirmed_txs"))["result"]["total"]
                == "1"
            )
            assert exchange(proc, next(frames(traces[1])), 3) == results[3:6]
            assert (
                json.loads(rpc(addr, None, "/num_unconfirmed_txs"))["result"]["total"]
                == "0"
            )
            print("timeout and delayed inclusion matched")
        finally:
            proc.kill()
    with Popen(
        [exe, "observe-http", "0"], stdin=PIPE, stdout=PIPE, stderr=PIPE, bufsize=0
    ) as proc:
        try:
            assert exchange(proc, init) == [genesis]
            host, port = proc.stderr.readline().strip().decode().split(":")
            addr = (host, int(port))
            with ws.session(addr) as (conn, f), ThreadPoolExecutor(1) as jobs:
                for h, trace in enumerate(traces, 1):
                    if h == 2:
                        failed = rpc(addr, call(b"bad"))
                        assert failed == wants[0][1], (failed[:210], wants[0][1][:210])
                    if h in wants:
                        tx, want = wants[h]
                        if h == 3:
                            conn.sendall(ws.frame(call(tx)))
                        elif h == 5:
                            pending = jobs.submit(
                                rpc, addr, None, "/broadcast_tx_commit?tx=0x" + tx.hex()
                            )
                        else:
                            pending = jobs.submit(rpc, addr, call(tx))
                        deadline = monotonic() + 4
                        while (
                            json.loads(rpc(addr, None, "/num_unconfirmed_txs"))[
                                "result"
                            ]["total"]
                            != "1"
                        ):
                            if h != 3 and pending.done():
                                raise AssertionError(pending.result()[:150])
                            assert monotonic() < deadline, h
                            sleep(0.01)
                        duplicate = json.loads(rpc(addr, call(tx)))
                        assert (
                            duplicate["error"]["data"]
                            == "error on broadcastTxCommit: tx already exists in mempool"
                        ), duplicate
                    replies = exchange(proc, next(frames(trace)), 3)
                    assert replies == results[3 * h - 3 : 3 * h]
                    if h in wants:
                        got = ws.read(f)[1] if h == 3 else pending.result()
                        pos = next(
                            (i for i, (a, b) in enumerate(zip(got, want)) if a != b),
                            min(len(got), len(want)),
                        )
                        assert got == want, (
                            h,
                            pos,
                            got[pos : pos + 120],
                            want[pos : pos + 120],
                        )
                        print(h, "commit response matched")
        finally:
            proc.kill()


if __name__ == "__main__":
    synthetic(2, observe=live)
