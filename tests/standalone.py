"""Compare complete devnets without feeding any reference state into Rattle."""
import json
import sys

from protocol import fields, oracle
from signed_check import execute
from signed_replay import ROOT, values

NETWORKS = ("empty", "v9-empty", "blob", "v9-blob", "comet-queries", "vesting", "v9-vesting",
            "staking", "v9-staking", "cli", "staking-lifecycle", "evidence", "gov", "v9-gov", "consensus", "v9-exec",
            "authz-feegrant", "v9-authz-feegrant", "utf8", "v9-utf8",
            "v9-upgrade", "v9-upgrade-boundary", "upgrade", "fibre", "hyperlane", "v9-hyperlane",
            "zkism-forwarding", "v9-zkism-forwarding", "ibc", "v9-ibc", "ibc-edge", "ibc-upgrades")


def run(net):
    path = ROOT / net / "abci.rec"
    requests, expected = [], []
    for req, answer, _ in oracle(path.read_bytes(), True):
        kind, _ = next(fields(req))
        if kind in (2, 3, 5, 6, 11, 16, 17, 20):
            requests.append(req)
            expected.append((kind + 1, next(fields(answer))))
    commits = transactions = 0
    for (kind, (result, want)), (tag, got) in zip(expected, execute(requests,latest_proofs=True), strict=True):
        context = net, commits + 1, kind
        if result == 1 and kind == 21:
            assert tag == 1 and got == want, (context, tag, got[:100], want[:100])
            continue
        assert result == tag == kind, (context, tag, got[:100])
        if kind in (6, 21):
            # Keep all block and transaction events in order.
            for field in range(2 if kind == 6 else 1, 5 if kind == 6 else 7):
                assert values(got, field) == values(want, field), (context, field)
            if kind == 21:
                transactions += len(values(got, 2))
        else:
            assert got == want, (context, got[:100], want[:100])
        commits += kind == 12
    assert commits == json.loads(path.with_name("meta.json").read_text())["committed_heights"]
    print(f"{net}: {commits} commits, {transactions} transaction results")


if __name__ == "__main__":
    for network in sys.argv[1:] or NETWORKS:
        run(network)
