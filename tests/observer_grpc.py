"""Live SDK reads and CometBFT streams from the same signed observer."""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory

import grpc
from apply_chain import synthetic
from commit_vectors import exe
from observer_stream import exchange
from protocol import fields, frame, frames, msg, num, oracle

block = "/tendermint.rpc.grpc.BlockAPI/"
methods = [
    "/cosmos.bank.v1beta1.Query/TotalSupply",
    "/cosmos.staking.v1beta1.Query/Validators",
    "/cosmos.bank.v1beta1.Query/Params",
]


def reference(init, stored):
    past = [init]
    calls = frames(check_output(["target/nodestore_oracle"], input=stored))
    for p, f in zip(calls, calls):
        past.extend([p, f, msg(11)])
        past.extend(msg(6, msg(2, path.encode())) for path in methods)
    return [
        dict(fields(next(fields(r))[1]))
        for q, r, _ in oracle(b"".join(map(frame, past)))
        if next(fields(q))[0] == 6
    ]


def check(ch, records, expected, h):
    def sdk(i):
        raw, call = ch.unary_unary(methods[i]).with_call(
            b"", timeout=5, metadata=(("x-cosmos-block-height", str(h)),)
        )
        want = expected[(h - 1) * len(methods) + i]
        assert raw == want.get(7, b""), (h, methods[i])
        assert dict(call.initial_metadata())["x-cosmos-block-height"] == str(h)

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(sdk, range(len(methods))))
    status = ch.unary_unary(block + "Status")(b"", timeout=5)
    assert dict(fields(dict(fields(status))[2]))[3] == h
    for i in sorted({1, h}):
        rec = records[i - 1]
        commit = ch.unary_unary(block + "Commit")(num(1, i), timeout=5)
        assert dict(fields(commit))[1] == rec[3]
        pieces = list(
            ch.unary_stream(block + "BlockByHeight")(num(1, i) + num(2, 1), timeout=5)
        )
        assert dict(fields(pieces[0]))[2] == rec[3]
        assert b"".join(dict(fields(dict(fields(p))[1]))[2] for p in pieces) == rec[1]
        assert dict(fields(pieces[-1]))[4] == 1


def live(init, traces, actual, stored):
    genesis, *results = frames(actual)
    expected = reference(init, stored)
    records = [dict(fields(r)) for r in frames(stored)]
    with TemporaryDirectory() as tmp:
        for lo, hi in [(0, 3), (3, 6)]:
            with Popen(
                [exe, "observe-http", "0", Path(tmp) / "observer", "--grpc-port=0"],
                stdin=PIPE,
                stdout=PIPE,
                stderr=PIPE,
                bufsize=0,
            ) as proc:
                try:
                    assert exchange(proc, init) == [genesis]
                    addr = proc.stderr.readline().strip().decode()
                    target = proc.stderr.readline().strip().decode()
                    with grpc.insecure_channel(target) as ch:
                        assert (
                            ch.unary_unary("/tendermint.rpc.grpc.BroadcastAPI/Ping")(
                                b"", timeout=5
                            )
                            == b""
                        )
                        if lo:
                            check(ch, records, expected, lo)
                        else:
                            try:
                                ch.unary_unary(block + "Status")(b"", timeout=5)
                            except grpc.RpcError as e:
                                assert e.code() == grpc.StatusCode.UNAVAILABLE
                            else:
                                raise AssertionError(
                                    "empty chain reported a committed tip"
                                )
                        for i in range(lo, hi):
                            assert (
                                exchange(proc, next(frames(traces[i])), 3)
                                == results[3 * i : 3 * i + 3]
                            )
                            check(ch, records, expected, i + 1)
                            with closing(HTTPConnection(addr, timeout=5)) as http:
                                http.request("GET", "/header")
                                assert (
                                    int(
                                        json.loads(http.getresponse().read())["result"][
                                            "header"
                                        ]["height"]
                                    )
                                    == i + 1
                                )
                finally:
                    proc.kill()
    print("Live HTTP, SDK and gRPC heights, signed blocks and restart matched")


if __name__ == "__main__":
    synthetic(2, observe=live)
