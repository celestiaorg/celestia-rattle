"""Compare SDK mempool requests on separate, identically initialized observers."""

from base64 import b64encode
from contextlib import contextmanager, closing
from http.client import HTTPConnection
import json
from subprocess import PIPE, Popen, check_output

import grpc
from apply_chain import synthetic
from commit_vectors import exe
from observer_stream import exchange
from protocol import fields, frame, frames, msg, num

gas = b"/celestia.core.v1.gas_estimation.GasEstimator/EstimateGasPrice"
broadcast = b"/cosmos.tx.v1beta1.Service/BroadcastTx"


@contextmanager
def observer(init):
    with Popen(
        [exe, "observe-http", "0", "--grpc-port=0", "--rest-port=0"],
        stdin=PIPE,
        stdout=PIPE,
        stderr=PIPE,
        bufsize=0,
    ) as p:
        try:
            exchange(p, init)
            port = p.stderr.readline().decode().strip().split(":")[1]
            with grpc.insecure_channel(p.stderr.readline().decode().strip()) as ch:
                yield p, port, ch, p.stderr.readline().decode().strip()
        finally:
            p.kill()


def requests(tx):
    for priority in range(5):
        yield gas, num(1, priority)
    for raw in (tx, b"", b"bad", msg(3, b"BLOB")):
        yield gas + b"AndUsage", msg(2, raw)
    for raw in (b"bad", b"", tx):
        for mode in (0, 1, 2, 3):
            yield broadcast, msg(1, raw) + num(2, mode)
    for priority in range(5):
        yield gas, num(1, priority)
    yield gas + b"AndUsage", msg(2, tx)


def live(init, traces, actual, stored, extra=None):
    calls = frames(check_output(["target/nodestore_oracle"], input=stored))
    records = [dict(fields(r)) for r in frames(stored)]
    failures = count = 0
    history = frame(msg(5, init))
    with observer(init) as (rp, port, _, _), observer(init) as (ap, _, ch, rest):
        for i, t in enumerate(traces):
            for raw in (next(calls), next(calls), msg(11)):
                history += frame(msg(5, raw))
            a = exchange(ap, next(frames(t)), 3)
            assert a == exchange(rp, next(frames(t)), 3)
            if not extra and i + 1 == len(records):
                break
            tx = extra or dict(fields(dict(fields(records[i + 1][1]))[2])).get(1)
            if not tx:
                continue
            items = list(requests(tx))
            # The Rust SDK's Comet client and its application run in separate
            # processes. Mirror successful admission in its ABCI check state.
            calls_for_height = []

            def post(path, q):
                return i == 1 and path == broadcast

            uri = b"/cosmos/tx/v1beta1/txs"

            def body(q):
                req = dict(fields(q))
                return json.dumps(
                    {"tx_bytes": b64encode(req[1]).decode(), "mode": req[2]}
                ).encode()

            for path, q in items:
                calls_for_height.append(
                    frame(msg(1, b"POST") + msg(2, uri) + msg(4, body(q)))
                    if post(path, q)
                    else frame(msg(1, b"GRPC") + msg(2, path) + msg(4, q))
                )
                if path == broadcast and dict(fields(q)) == {1: tx, 2: 2}:
                    calls_for_height.append(frame(msg(5, msg(8, msg(1, tx)))))
            want = frames(
                check_output(
                    ["target/rest_oracle", port],
                    input=history + b"".join(calls_for_height),
                )
            )
            for j, ((path, q), w) in enumerate(zip(items, want, strict=True)):
                count += 1
                w = dict(fields(w))
                if post(path, q):
                    with closing(HTTPConnection(rest, timeout=5)) as conn:
                        conn.request("POST", uri.decode(), body(q))
                        response = conn.getresponse()
                        data = response.read()
                        assert (response.status, data) == (w[1], w[2]), (
                            j,
                            data[:160],
                            w[2][:160],
                        )
                    continue
                expected = (w.get(1, 0), w.get(2, b""), w.get(5, b""))
                try:
                    got = (0, b"", ch.unary_unary(path.decode())(q, timeout=5))
                except grpc.RpcError as e:
                    got = (e.code().value[0], e.details().encode(), b"")
                if extra and j == 22:
                    import struct

                    assert struct.unpack("<d", expected[2][1:])[0] > 0.004
                if got != expected:
                    failures += 1
                    print(i, j, repr(got)[:250], repr(expected)[:250])
    print(count, "SDK requests", failures, "differences")
    assert not failures


def busy(path):
    """A 1x1 governance square puts one valid transfer over 70% occupancy."""
    from apply_chain import address, ec, encode, genesis, history, sign
    from hashlib import sha256
    import json

    chain = dict(fields(next(fields(history("empty")[0]))[1]))[2]
    home = path / "validator"
    pub = check_output([exe, "validator-init", home, chain])
    addr = sha256(pub).digest()[:20]
    sender = ec.generate_private_key(ec.SECP256K1())
    a = address(sender)
    init, _, time = genesis(pub, a, addr)
    body = dict(fields(next(fields(init))[1]))
    g = json.loads(body[5])
    g["blob"]["params"]["gov_max_square_size"] = "1"
    body[5] = json.dumps(g).encode()
    init = msg(5, encode(body))
    log = path / "log"
    time[1] += 1
    check_output(
        [exe, "observe-stream", log, f"--solo={home}"],
        input=frame(init) + frame(msg(8, encode(time))),
    )
    trace = list(frames(log.read_bytes()))[-1]
    events = [dict(fields(v)) for k, v in fields(trace) if k == 8]
    block = b"".join(dict(fields(e[5]))[2] for e in events if 5 in e)
    pre = dict(fields(events[-1][2]))
    sig = num(1, 2) + msg(2, addr) + msg(3, pre[5]) + msg(4, pre[8])
    commit = num(1, 1) + msg(3, pre[4]) + msg(4, sig)
    val = msg(1, addr) + msg(2, msg(1, pub)) + num(3, 2)
    vals = msg(1, val) + msg(2, val)
    stored = frame(msg(1, block) + msg(2, vals) + msg(3, commit))
    tx = sign(sender, a, seq=0, account=2, chain=chain, memo=b"x" * 96, fee_amount=1200)
    assert 358 < len(tx) < 512
    live(init, [frame(trace)], None, stored, tx)


if __name__ == "__main__":
    from pathlib import Path
    from tempfile import TemporaryDirectory

    synthetic(2, observe=live)
    with TemporaryDirectory() as tmp:
        busy(Path(tmp))
