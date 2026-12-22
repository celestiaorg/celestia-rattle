"""Reject non-object module genesis messages with the SDK's typed errors."""

import json

from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history


def run(net):
    body = next(fields(history(net)[0]))[1]
    raw = dict(fields(body))[5]
    g = json.loads(raw)
    total = 0
    for name in (
        "capability",
        "auth",
        "bank",
        "distribution",
        "staking",
        "slashing",
        "gov",
        "mint",
        "ibc",
        "evidence",
        "transfer",
        "blob",
        "feegrant",
        "authz",
        "interchainaccounts",
        "circuit",
        "hyperlane",
        "warp",
        "zkism",
        "forwarding",
        "fibre",
        "valaddr",
    ):
        if name not in g:
            continue
        values = [[], False]
        if name in ("auth", "distribution", "staking", "slashing", "bank"):
            values.extend([None, -12, 42.0, 1.25, "one\ntwo"])
        for value in values:
            data = json.dumps(g | {name: value}).encode()
            req = msg(5, body.replace(msg(5, raw), msg(5, data)))
            want = next(fields(oracle(frame(req))[0][1]))
            got = execute([req])[0]
            assert want == got and want[0] == 1, (net, name, value, want, got)
            total += 1
    print(net, total, "genesis type errors matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
