"""Exercise real h2c with grpcio and compare SDK queries against Rust."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory

import grpc
from block_api import request
from protocol import fields, frame, frames, msg, num
from rpc import exe, fixture, gzip, json, root


def sdk(path, *options, wire=False):
    history = []
    calls = []
    height = 0
    for record in frames(path.read_bytes().split(b"\n", 1)[1]):
        req = next(frames(record))
        history.append(req)
        if next(fields(req))[0] == 20:
            history.append(msg(11))
            height += 1
            if height in (1, 4):
                for p in (
                    b"/cosmos.bank.v1beta1.Query/Params",
                    b"/cosmos.bank.v1beta1.Query/TotalSupply",
                    b"/cosmos.staking.v1beta1.Query/Validators",
                ):
                    history.append(msg(6, msg(2, p) + num(3, height)))
                    calls.append((p, height))
    latest = [
        (p, 0) for p in check_output(["target/oracle", "--query-paths"]).splitlines()
    ]
    for method in (
        "GetAuthnDescriptor",
        "GetChainDescriptor",
        "GetCodecDescriptor",
        "GetConfigurationDescriptor",
        "GetQueryServicesDescriptor",
        "GetTxDescriptor",
    ):
        latest.append(
            (f"/cosmos.base.reflection.v2alpha1.ReflectionService/{method}".encode(), 0)
        )
    for method in (
        "TxEncode",
        "TxDecode",
        "TxEncodeAmino",
        "TxDecodeAmino",
        "Simulate",
    ):
        latest.append((f"/cosmos.tx.v1beta1.Service/{method}".encode(), 0))
    for method in ("Config", "Status"):
        latest.append((f"/cosmos.base.node.v1beta1.Service/{method}".encode(), 0))
    latest.append((b"/cosmos.bank.v1beta1.Query/Params", 6000))
    cases = [(p, h, b"") for p, h in latest]
    if wire:
        from query_wire import probes
        from service_wire import rows

        cases.extend((p, 0, data) for p, data in probes())
        cases.extend((p, 0, data) for p, data in rows())
    raw = b"".join(
        map(
            frame,
            history
            + [msg(6, msg(1, data) + msg(2, p) + num(3, h)) for p, h, data in cases],
        )
    )
    cases = [(p, h, b"") for p, h in calls] + cases
    from query_wire import log_as_go

    responses = frames(check_output(["target/oracle", "--grpc", *options], input=raw))
    items = []
    for (p, h, data), r in zip(cases, responses, strict=True):
        m = dict(fields(r))
        items.append(
            {
                "grpc": p.decode(),
                "req": data.hex(),
                "height": h,
                "returned": None if m.get(9) == 2**64 - 1 else m.get(9),
                "code": m.get(1, 0),
                "message": log_as_go(m.get(3, b""), data).decode(errors="replace"),
                "frames": [m.get(7, b"").hex()],
            }
        )
    return items


def test(n, path):
    store = path.with_suffix(".blocks")
    state = path.with_suffix(".consensus")
    if not state.exists():
        b, s, j = frames(
            check_output([exe, "import-blocks"], input=b"".join(fixture(n)))
        )
        store.write_bytes(b)
        state.write_bytes(s)
        path.write_bytes(j)
    doc = json.loads(
        gzip.decompress((root.parent / "rpccorpus" / n / "corpus.json.gz").read_bytes())
    )
    cases = [r for r in doc["entries"] if r["kind"] == "grpc"]
    config = path.with_suffix(".public")
    config.write_bytes(
        next(
            dict(fields(request(c)))[3] for c in cases if c["grpc"].endswith("/Status")
        )
    )
    options = ["--minimum-gas-price=0.005"] if n == "staking" else []
    cases += sdk(path, *options, wire=n == "staking")
    cases.extend(
        [
            {
                "grpc": "/tendermint.rpc.grpc.BroadcastAPI/BroadcastTx",
                "code": 12,
                "message": "BroadcastTx: use broadcast_tx_commit",
            },
            {
                "grpc": "/unknown.Service/Missing",
                "code": 12,
                "message": "unknown service unknown.Service",
            },
            {
                "grpc": "/cosmos.bank.v1beta1.Query/Missing",
                "code": 12,
                "message": "unknown method Missing for service cosmos.bank.v1beta1.Query",
            },
            {
                "grpc": "/cosmos.bank.v1beta1.Query/Params",
                "height": -1,
                "code": 2,
                "message": "codespace sdk code 18: invalid request: cannot query with height < 0; please provide a valid height",
            },
        ]
    )
    for val, reason in [("abc", "invalid syntax"), (str(2**63), "value out of range")]:
        cases.append(
            {
                "grpc": "/cosmos.bank.v1beta1.Query/Params",
                "height": val,
                "code": 2,
                "message": f'codespace sdk code 18: invalid request: Baseapp.RegisterGRPCServer: invalid height header "x-cosmos-block-height": strconv.ParseInt: parsing "{val}": {reason}',
            }
        )

    def check(item):
        method = item["grpc"]
        req = bytes.fromhex(item.get("req", ""))
        try:
            if "BlockBy" in method:
                result = list(channel.unary_stream(method)(req, timeout=10))
            else:
                md = (
                    (("x-cosmos-block-height", str(item["height"])),)
                    if item.get("height")
                    else ()
                )
                raw, call = channel.unary_unary(method).with_call(
                    req, timeout=10, metadata=md
                )
                result = [raw]
                expected = str(item["returned"]) if item.get("returned") else None
                if (
                    dict(call.initial_metadata()).get("x-cosmos-block-height")
                    != expected
                ):
                    return (method, "height")
        except grpc.RpcError as e:
            if (e.code().value[0], e.details()) == (
                item.get("code"),
                item.get("message"),
            ):
                return None
            return (
                method,
                e.code().value[0],
                e.details()[:80],
                item.get("code"),
                item.get("message", "")[:80],
            )
        if item.get("code") or result != [bytes.fromhex(v) for v in item["frames"]]:
            return method, "bytes", len(result[0]), item.get("code")

    with Popen(
        [exe, "grpc", path, store, state, "0", config, *options], stdout=PIPE
    ) as proc:
        try:
            addr = proc.stdout.readline().decode().strip()
            assert addr.startswith("127.0.0.1:")
            with (
                grpc.insecure_channel(addr) as channel,
                ThreadPoolExecutor(max_workers=5) as pool,
            ):
                errors = [e for e in pool.map(check, cases) if e]
        finally:
            proc.terminate()
    print(n, len(cases), "gRPC calls", len(errors), "differences")
    for e in errors[:12]:
        print(e)
    return len(errors)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        assert sum(test(n, Path(tmp) / n) for n in ("staking", "blob", "ibc")) == 0
