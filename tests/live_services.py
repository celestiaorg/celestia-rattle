"""Compare SDK gateway and gRPC with Rust using the observer's JSON-RPC endpoint."""

from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection
import json
from pathlib import Path
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory

import grpc
from observer_stream import exchange, receive
from protocol import fields, frame, frames, msg
from rpc_chain import fixture, exe, root
from rest import request
from status_rpc import public_config


def requests(pairs):
    base = "/cosmos/base/tendermint/v1beta1/"
    for suffix in (
        "syncing",
        "blocks/latest",
        "validatorsets/latest",
        "validatorsets/latest?pagination.limit=1",
        "validatorsets/latest?pagination.offset=300&pagination.limit=4",
    ):
        yield request(base + suffix)
    for h in range(len(pairs) + 2):
        for kind in ("blocks", "validatorsets"):
            yield request(base + kind + "/" + str(h))
        yield request("/cosmos/tx/v1beta1/txs/block/" + str(h))
    for params in (
        "query=tx.height%3E0",
        "query=tx.height%3E0&limit=2&page=2&order_by=ORDER_BY_DESC",
        "query=tx.height%3D999999",
        "query=bad",
        "query=tx.height%3E0&page=999",
    ):
        yield request("/cosmos/tx/v1beta1/txs?" + params)
    ids = ["00" * 32]
    first = True
    for h, (block, _) in enumerate(pairs, 1):
        for k, tx in fields(dict(fields(block))[2]):
            if k == 1:
                if first:
                    for params in (
                        "pagination.offset=123",
                        "pagination.limit=1",
                        "pagination.reverse=true&pagination.limit=1",
                    ):
                        yield request(f"/cosmos/tx/v1beta1/txs/block/{h}?{params}")
                    first = False
                obj = dict(fields(tx))
                inner = obj[1] if obj.get(3) in (b"INDX", b"BLOB") else tx
                ids.append(sha256(inner).hexdigest())
    for key in ids[:15] + ["ab", "xyz"]:
        yield request("/celestia/core/v1/tx/" + key)
        yield request("/cosmos/tx/v1beta1/txs/" + key)
    yield request(
        "/celestia/core/v1/tx/batch", "POST", json.dumps({"tx_ids": ids[:15]}).encode()
    )


def diff(a, w):
    i = next((i for i, (x, y) in enumerate(zip(a, w)) if x != y), min(len(a), len(w)))
    return i, a[max(0, i - 6) : i + 70], w[max(0, i - 6) : i + 70]


def check(net, path):
    genesis = root.parent / "rpccorpus" / net / "genesis.json"
    cfg = path / "config"
    cfg.write_bytes(public_config(net))
    _, blocks = fixture(net)
    it = frames(blocks)
    pairs = list(zip(it, it, strict=True))
    cmd = [
        exe,
        "observe-http",
        "0",
        f"--genesis={genesis}",
        f"--public-config={cfg}",
        "--grpc-port=0",
        "--rest-port=0",
    ]
    errors = 0
    with Popen(cmd, stdin=PIPE, stdout=PIPE, stderr=PIPE, bufsize=0) as proc:
        try:
            receive(proc)
            rpc, target, rest = [
                proc.stderr.readline().strip().decode() for _ in range(3)
            ]
            for block, commit in pairs:
                exchange(proc, msg(7, msg(1, block) + msg(2, commit)), 3)
            # Rust's SDK requires a committed application before it consults
            # the configured CometBFT client. Replay the same local history.
            from rest import prepare

            history = prepare(path / net, net)
            items = list(requests(pairs))
            expected = frames(
                check_output(
                    ["target/rest_oracle", rpc.split(":")[1]],
                    input=history + b"".join(map(frame, items)),
                )
            )
            with grpc.insecure_channel(target) as ch:
                for raw, w in zip(items, expected, strict=True):
                    q, w = dict(fields(raw)), dict(fields(w))
                    with closing(HTTPConnection(rest, timeout=8)) as conn:
                        conn.request(q[1].decode(), q[2].decode(), q[4])
                        r = conn.getresponse()
                        a = r.read()
                        if (r.status, a) != (w[1], w[2]):
                            print("HTTP", q[2], r.status, w[1], diff(a, w[2]))
                            errors += 1
                    if w[1] == 200:
                        got = ch.unary_unary(w[3].decode())(w.get(4, b""), timeout=5)
                        if got != w.get(5, b""):
                            print("gRPC", q[2], diff(got, w.get(5, b"")))
                            errors += 1
        finally:
            proc.kill()
    print(net, len(items), errors)
    assert not errors


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        for net in ("staking", "blob", "ibc"):
            check(net, Path(tmp))
