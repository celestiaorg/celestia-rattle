"""Reject queries outside ibc-go's module_query_safe list before routing them."""

from protocol import msg
from safe_queries import request
from signed_scenario import compare

UPGRADED = b"/ibc.core.client.v1.Query/UpgradedConsensusState"
PARAMS = b"/cosmos.bank.v1beta1.Query/Params"


def scenario(a, b, keys, tx, legacy):
    cases = [[(UPGRADED, b"")], [(PARAMS, b""), (UPGRADED, b"")], [(PARAMS, b"")]]
    return [[tx(0, i, request(a, *q))] for i, q in enumerate(cases)], None, lambda h: []


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        want = compare(net, scenario, recorded="safe-admission", version=version)
        got = [r["results"][0][:2] for r in want if "results" in r]
        assert got == [[8, "ibc"], [8, "ibc"], [0, ""]]
