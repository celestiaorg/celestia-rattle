"""Differential JSON decoding across the registered Cosmos SDK message types."""

import json
import os
import re
from pathlib import Path
from subprocess import check_output

from commit_vectors import exe
from protocol import frame, frames


def cases():
    source = Path(os.getenv("CELESTIA_RS", "../celestia-rs"))
    schema = json.loads(
        (source / "conformance/fixtures/txdecode/registry.json").read_bytes()
    )
    table = (
        source / "crates/tier-3-app-modules/txdecode/src/jsonpb_table.rs"
    ).read_text()
    shapes = {
        row.split('"')[1]: re.findall(
            r'orig:"([^"]+)",json:"([^"]*)",num:\d+,.*?shape:"([^"]+)"', row
        )
        for row in table.splitlines()
        if row.strip().startswith("Msg{name:")
    }
    messages = next(
        i for i in schema["interfaces"] if i["proto_name"] == "cosmos.base.v1beta1.Msg"
    )
    parents = {
        "cosmos.evidence.v1beta1.Evidence": (
            "cosmos.evidence.v1beta1.MsgSubmitEvidence",
            "evidence",
        ),
        "cosmos.feegrant.v1beta1.FeeAllowanceI": (
            "cosmos.feegrant.v1beta1.MsgGrantAllowance",
            "allowance",
        ),
        "cosmos.auth.v1.ModuleCredential": (
            "cosmos.staking.v1beta1.MsgCreateValidator",
            "pubkey",
        ),
        "cosmos.authz.v1beta1.Authorization": (
            "cosmos.authz.v1beta1.MsgGrant",
            "grant",
            "authorization",
        ),
        "cosmos.gov.v1beta1.Content": (
            "cosmos.gov.v1beta1.MsgSubmitProposal",
            "content",
        ),
        "ibc.core.client.v1.Misbehaviour": (
            "ibc.core.client.v1.MsgUpdateClient",
            "clientMessage",
        ),
        "ibc.core.client.v1.ClientState": (
            "ibc.core.client.v1.MsgCreateClient",
            "clientState",
        ),
        "ibc.core.client.v1.ConsensusState": (
            "ibc.core.client.v1.MsgCreateClient",
            "consensusState",
        ),
    }
    roots = {m["message"]: () for m in messages["impls"]}
    for interface in schema["interfaces"]:
        if owner := parents.get(interface["proto_name"]):
            for impl in interface["impls"]:
                roots[impl["message"]] = owner
    paths = {name: (name, ()) for name in roots}
    queue = list(paths)
    for parent in queue:
        root, path = paths[parent]
        for orig, alias, shape in shapes[parent]:
            if not shape.split()[-1].startswith("M:"):
                continue
            child = shape.split()[-1][2:]
            if child in shapes and child not in paths:
                paths[child] = (root, ((alias or orig, shape.startswith("[")),) + path)
                queue.append(child)

    def wrap(name, fields):
        root, path = paths[name]
        for key, repeated in path:
            fields = {key: [fields] if repeated else fields}
        item = {"@type": "/" + root, **fields}
        if roots[root]:
            owner, *keys = roots[root]
            for key in reversed(keys):
                item = {key: item}
            item = {"@type": "/" + owner, **item}
        return item

    for name in paths:
        yield name, wrap(name, {})
        combined = {}
        for orig, alias, shape in shapes[name]:
            if shape == "I":
                continue
            typ = shape.split()[-1]
            val = {
                "string": "example",
                "uint32": 42,
                "int32": -2,
                "uint64": "4294967297",
                "int64": "-4294967297",
                "bool": True,
                "T": "2025-12-31T23:59:59.001Z",
                "D": "1h2m3.0004s",
                "B": "AQID",
                "W:Any": {"@type": "/cosmos.bank.v1beta1.MsgSend"},
            }.get(typ, {})
            if typ.startswith("C:"):
                val = "a1" * 32 if "HexAddress" in typ else "123"
            if shape.startswith("["):
                val = [val, val]
            combined[orig] = val
            extra = []
            if typ == "B":
                extra = [[0, 255, None], "AQI="]
            if typ == "T":
                extra = ["0001-01-01T00:00:00Z", "2020-04-03T05:11:42.1-01:30"]
            if typ == "D":
                extra = ["-0.5s", "0"]
            if typ in ("uint32", "int32", "uint64", "int64"):
                extra = ["null", "001", "-1", 2**64]
            if shape.startswith("["):
                extra.extend([[None], []])
            for value in (val, None, False, *extra):
                yield (name, orig, value), wrap(name, {alias or orig: value})
        yield (name, "combined"), wrap(name, combined)


def run(version):
    labels, items = zip(*cases(), strict=True)
    stream = b"".join(
        frame(json.dumps({"messages": [item]}).encode()) for item in items
    )
    expected = check_output(["target/decoder_oracle", version], input=stream)
    actual = check_output([exe, "ica-decode", version], input=stream)
    failed = []
    for name, a, b in zip(labels, frames(expected), frames(actual), strict=True):
        if a != b:
            i = next(
                (i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b))
            )
            failed.append((name, i, a[i : i + 27], b[i : i + 27]))
    print(version, len(items), len(failed))
    for row in failed[:20]:
        print(row)
    assert not failed


if __name__ == "__main__":
    for version in ("10", "9"):
        run(version)
