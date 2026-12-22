"""Compare legacy Amino service queries with the live app and Go StdTx corpus."""

import json
import os
from pathlib import Path

from commit_vectors import check_output, exe
from protocol import fields, frame, frames, msg, oracle
from signed_redelegation import history


def run(net):
    root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs"))
    path = (
        root
        / "conformance/aminoschema"
        / ("vectors_v9.json" if net.startswith("v9") else "vectors.json")
    )
    cases = json.loads(path.read_bytes())
    schema = (
        root
        / "crates/tier-1-protocol-types/legacy-amino/src"
        / ("schema_v9.json" if net.startswith("v9") else "schema.json")
    )
    types = json.loads(schema.read_bytes())["types"]
    root_type = next(t for t in types.values() if t["go"] == "legacytx.StdTx")
    interface = types[types[root_type["fields"][0]["type"]]["elem"]]
    for records in interface["iface"]["implementers"].values():
        for key in records:
            reg = types[key]["registered"]
            name = reg["name"]
            obj = {
                "type": "cosmos-sdk/StdTx",
                "value": {"msg": [{"type": name, "value": {}}]},
            }
            cases.append({"name": name, "op": "encode", "input": json.dumps(obj)})
            empty = bytes.fromhex(root_type["registered"]["prefix"]) + msg(
                1, bytes.fromhex(reg["prefix"])
            )
            cases.append({"name": name, "op": "decode", "input": empty.hex()})
    for op in ("encode", "decode"):
        for raw in (
            b"",
            b"\x0a\x00",
            b"\x08\x01",
            b"\x0a\x01\xff",
            b"\x0a\x02a",
            b"\x00",
            b"\xff",
            b"\x0a\x80",
            b"\x12\x03x",
            b"\x0a\x04\x28\x28\x16\xa9\x0a\x00",
        ):
            cases.append({"name": raw.hex(), "op": op, "input": "", "raw": raw})
    requests = history(net)[:3]
    for item in cases:
        op = item["op"]
        data = (
            item["input"].encode() if op == "encode" else bytes.fromhex(item["input"])
        )
        service = b"/cosmos.tx.v1beta1.Service/Tx" + op.title().encode() + b"Amino"
        requests.append(msg(6, msg(1, item.get("raw", msg(1, data))) + msg(2, service)))
    raw = b"".join(map(frame, requests))
    expected = oracle(raw)[3:]
    actual = list(frames(check_output([exe, "abci-signed"], input=raw)))[3:]
    failures = []
    for item, (_, response, _), got in zip(cases, expected, actual, strict=True):
        if response != got:

            def value(raw):
                r = dict(fields(next(fields(raw))[1]))
                return r.get(1, 0), r.get(10), r.get(3, r.get(7, b""))

            a, b = value(response), value(got)
            pos = next((i for i, (x, y) in enumerate(zip(a[2], b[2])) if x != y), 0)
            failures.append(
                (
                    item["op"],
                    item["name"],
                    a[:2],
                    b[:2],
                    a[2][pos : pos + 92],
                    b[2][pos : pos + 92],
                )
            )
    print(net, len(cases), len(failures))
    assert not failures, failures[:4]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
