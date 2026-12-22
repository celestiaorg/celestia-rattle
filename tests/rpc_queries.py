"""Compare JSON-RPC 2.0 responses with Rust application and RPC libraries."""

import json
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from commit_vectors import exe
from protocol import fields, frame, frames, msg, oracle
from store_queries import cases


def test(net):
    queries = list(cases(net))
    start = [q for q in queries if next(fields(q))[0] != 6]
    queries = [msg(3)] + list(
        dict.fromkeys(q for q in queries if next(fields(q))[0] == 6)
    )
    rows = oracle(b"".join(map(frame, start + queries)))[len(start) :]
    rust = bytearray()
    calls = []
    for i, (q, reply, _) in enumerate(rows):
        tag, b = next(fields(q))
        m = dict(fields(b))
        path = m.get(2, b"")
        rust += frame(path) + frame(reply)
        params = {
            "path": path.decode(),
            "data": m.get(1, b"").hex(),
            "height": str(
                int.from_bytes(m.get(3, 0).to_bytes(8, "little"), "little", signed=True)
            ),
            "prove": bool(m.get(4)),
        }
        calls.append(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": i,
                    "method": "abci_info" if tag == 3 else "abci_query",
                    "params": params,
                }
            ).encode()
        )
    expected = check_output(["target/rpc_oracle"], input=rust)
    with TemporaryDirectory() as tmp:
        journal = Path(tmp) / "queries"
        check_output([exe, "abci-signed", journal], input=b"".join(map(frame, start)))
        results = check_output([exe, "rpc", journal], input=b"".join(map(frame, calls)))
    errors = []
    for q, got, want in zip(calls, frames(results), frames(expected), strict=True):
        if got != want:
            errors.append((q, got[:133], want[:133]))
    assert not errors, (len(errors), errors[:2])
    print(net, len(rows), "RPC bodies matched")


if __name__ == "__main__":
    for net in ["empty", "v9-empty"]:
        test(net)
