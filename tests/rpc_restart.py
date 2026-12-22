"""Reopen an SDK database and compare signed pool checks with the Rust app."""

import base64
import hashlib
import json
import os
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from commit_vectors import exe
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from protocol import fields, frame, frames, msg
from signed_check import send
from signed_redelegation import history
from signed_scenario import compare


def test(net, tmp, transport=None):
    cases = []
    init = dict(fields(next(fields(history(net)[0]))[1]))

    def scenario(a, b, keys, tx, legacy):
        for seq in range(4):
            ordinary = tx(0, seq, send(a, b, 11))
            fields_tx = dict(fields(ordinary))
            cases.append(ordinary)
            # A fresh check context signs against account number zero.
            body = msg(1, fields_tx[1]) + msg(2, fields_tx[2])
            doc = body + msg(3, init[2])
            r, s = utils.decode_dss_signature(
                keys[0].sign(doc, ec.ECDSA(hashes.SHA256()))
            )
            s = min(s, keys[0].curve.group_order - s)
            cases.append(body + msg(3, r.to_bytes(32, "big") + s.to_bytes(32, "big")))
        return [[]], [], lambda h: []

    prefix = compare(net, scenario)
    chain = dict(fields(next(fields(prefix[0][0]))[1]))[2]
    raw = b"".join(frame(q) for q, _, _ in prefix)

    def run(data, *flags):
        out = check_output(
            ["target/oracle", "--sync-chain=" + chain.decode(), *flags],
            input=data,
            env=dict(os.environ, ORACLE_SNAPSHOT_HOME=str(tmp)),
        )
        it = frames(out)
        return [r for _, r, _ in zip(it, it, it)]

    assert run(raw) == [r for _, r, _ in prefix]

    def reference(*flags):
        responses = run(b"".join(frame(msg(8, msg(1, t))) for t in cases), *flags)
        return list(
            frames(
                check_output(
                    ["target/rpc_oracle"],
                    input=b"".join(frame(b"check_tx") + frame(r) for r in responses),
                )
            )
        )

    expected = reference()
    path = tmp / "journal"
    check_output([exe, "abci-signed", path], input=raw)

    def call(i, method, params):
        return frame(json.dumps({"id": i, "method": method, "params": params}).encode())

    def enc(t):
        return base64.b64encode(t).decode()

    stream = b"".join(call(i, "check_tx", [enc(t)]) for i, t in enumerate(cases))
    actual = frames(check_output([exe, "rpc-pool", path], input=stream))
    for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
        assert x == y, (i, x[:310], y[:310])
    before = path.read_bytes()
    high = "--minimum-gas-price=1.5"
    for price in ("0", "0.033333333333333333", "0.033333333333333334", "1.5"):
        option = "--minimum-gas-price=" + price
        priced = reference(option)
        got = list(frames(check_output([exe, "rpc-pool", option, path], input=stream)))
        assert priced == got, (price, priced[1][:260], got[1][:260])
        if option == high:
            assert priced != expected
            expensive = priced
    assert path.read_bytes() == before
    good = cases[1]
    key = enc(hashlib.sha256(good).digest())
    replay = (
        call(0, "broadcast_tx_sync", [enc(good)])
        + call(1, "tx_status", [key])
        + call(2, "unconfirmed_txs", [])
        + call(3, "num_unconfirmed_txs", [])
    )
    results = [
        json.loads(x)["result"]
        for x in frames(check_output([exe, "rpc-pool", path], input=replay))
    ]
    assert results[0]["code"] == 0 and results[1]["status"] == "PENDING", results[:2]
    assert results[2]["txs"] == [enc(good)] and results[3]["total"] == "1"
    restricted = [
        json.loads(x)["result"]
        for x in frames(
            check_output(
                [exe, "rpc-pool", path, high],
                input=call(0, "broadcast_tx_sync", [enc(good)])
                + call(1, "num_unconfirmed_txs", []),
            )
        )
    ]
    assert restricted[0]["code"] == 13 and restricted[1]["total"] == "0", restricted
    assert path.read_bytes() == before
    if transport:
        transport(path, stream, expected, replay, results, expensive)
    print(net, 5 * len(expected), "Rust restart checks and pending admission passed")


if __name__ == "__main__":
    for net in ["empty", "v9-empty"]:
        with TemporaryDirectory() as tmp:
            test(net, Path(tmp))
