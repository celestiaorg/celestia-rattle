"""Refuse inclusion proofs over gRPC from v11, but not over the CometBFT RPC.

The text is from celestia-app v11.0.3, app/external_query.go.
"""

from fresh_signers import requests
from protocol import fields, msg
from signed_check import execute

SERVICE = b"/cosmos.base.tendermint.v1beta1.Service/ABCIQuery"
PATHS = [b"/custom/txInclusionProof/0", b"custom/shareInclusionProof", b"/custom/other"]
REFUSED = b"is not served over this endpoint; use the CometBFT RPC routes tx, tx_search"


def answers(version):
    outer = [msg(6, msg(1, msg(2, p)) + msg(2, SERVICE)) for p in PATHS]
    direct = [msg(6, msg(2, p)) for p in PATHS]
    out = execute(requests(version, [[]]) + outer + direct)[-6:]
    return [REFUSED in body for _, body in out]


if __name__ == "__main__":
    assert answers(10) == [False] * 6
    assert answers(11) == [True, True] + [False] * 4
    print("inclusion proofs refused")
