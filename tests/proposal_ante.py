"""Replay every distinct ante vector as a one-transaction proposal."""

import json
from base64 import b64decode
from subprocess import check_output

from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history
from signed_replay import ROOT


# ante_vectors.py compares these with Go.
DIFFERENT = {("basic.json", "fee-negative")} | {
    ("fee-boundaries.json", f"fee-boundary-{i}-check") for i in range(1, 5)
}


def transactions():
    items = {}
    for path in sorted((ROOT.parent / "antevectors").glob("*.json.zst")):
        for v in json.loads(check_output(["zstd", "-dc", path]))["vectors"]:
            items.setdefault(b64decode(v["tx"]), (path.stem, v["name"]))
    assert items
    return {raw: name for raw, name in items.items() if name not in DIFFERENT}


def run(net, items):
    requests = history(net)[:3] + [
        msg(16, num(1, 10000000) + msg(2, raw) + num(5, 2)) for raw, _ in items
    ]
    expected = oracle(b"".join(map(frame, requests)))[3:]
    actual = execute(requests)[3:]
    diff = [
        name
        for name, (_, r, _), got in zip(
            (name for _, name in items), expected, actual, strict=True
        )
        if next(fields(r)) != got
    ]
    print(net, len(items), len(diff))
    assert not diff, diff[:12]


if __name__ == "__main__":
    items = list(transactions().items())
    for net in ("empty", "v9-empty"):
        run(net, items)
