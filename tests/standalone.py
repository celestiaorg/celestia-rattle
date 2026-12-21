"""Compare complete devnets without feeding any reference state into Rattle."""
import json
import sys
import subprocess

from protocol import fields, frame, frames, oracle
from signed_check import TARGET
from signed_replay import ROOT, values

NETWORKS = ("empty", "v9-empty", "blob", "v9-blob", "comet-queries", "vesting", "v9-vesting",
            "staking", "v9-staking", "cli", "staking-lifecycle", "evidence", "gov", "v9-gov", "consensus", "v9-exec",
            "authz-feegrant", "v9-authz-feegrant", "utf8", "v9-utf8",
            "v9-upgrade", "v9-upgrade-boundary", "upgrade", "fibre", "hyperlane", "v9-hyperlane",
            "zkism-forwarding", "v9-zkism-forwarding", "ibc", "v9-ibc", "ibc-edge", "ibc-upgrades")


def run(net):
    path = ROOT / net / "abci.rec"
    records = oracle(path.read_bytes(), True)
    requests = b"".join(frame(req) for req, _, _ in records)
    output = subprocess.check_output(
        [TARGET / "celestia-signed", "abci-signed-latest"], input=requests
    )
    commits = transactions = 0
    for i, ((req, want, _), got) in enumerate(zip(records, frames(output), strict=True)):
        kind, _ = next(fields(req))
        if got != want:
            offset = next((n for n, (x, y) in enumerate(zip(got, want)) if x != y),
                          min(len(got), len(want)))
            raise AssertionError((net, i, kind, commits, offset,
                                  got[offset:offset+48], want[offset:offset+48]))
        if kind == 20:
            tag, result = next(fields(got))
            if tag == 21:
                transactions += len(values(result, 2))
        commits += kind == 11
    assert commits == json.loads(path.with_name("meta.json").read_text())["committed_heights"]
    print(f"{net}: {commits} commits, {transactions} transaction results, {len(records)} replies")


if __name__ == "__main__":
    for network in sys.argv[1:] or NETWORKS:
        run(network)
