"""Legacy proposal content validation and disabled governance routes."""

import hashlib
from functools import partial
from protocol import msg
from signed_check import bech32
from signed_scenario import compare
from signed_gov import configure

CONTENTS = [
    b"cosmos.gov.v1beta1.TextProposal",
    b"cosmos.params.v1beta1.ParameterChangeProposal",
    b"cosmos.upgrade.v1beta1.SoftwareUpgradeProposal",
    b"cosmos.upgrade.v1beta1.CancelSoftwareUpgradeProposal",
    b"ibc.core.client.v1.ClientUpdateProposal",
    b"ibc.core.client.v1.UpgradeProposal",
]


def any_msg(name, body):
    return msg(1, b"/" + name) + msg(2, body)


def scenario(a, b, keys, tx, legacy, mode):
    gov = bech32(hashlib.sha256(b"gov").digest()[:20])

    def proposal(
        kind=CONTENTS[0], title=b"Title", desc=b"Summary", amount=b"1000", owner=gov
    ):
        content = msg(1, any_msg(kind, msg(1, title) + msg(2, desc))) if kind else b""
        fee = msg(2, msg(1, b"utia") + msg(2, amount)) if amount else b""
        if mode == "beta":
            return any_msg(
                b"cosmos.gov.v1beta1.MsgSubmitProposal", content + fee + msg(3, a)
            )
        execute = any_msg(
            b"cosmos.gov.v1.MsgExecLegacyContent",
            content + msg(2, owner if mode == "v1" else a),
        )
        if mode == "direct":
            return execute
        return any_msg(
            b"cosmos.gov.v1.MsgSubmitProposal",
            msg(1, execute) + fee + msg(3, a) + msg(5, title) + msg(6, desc),
        )

    items = [proposal(kind) for kind in CONTENTS]
    if mode == "beta":
        items.extend(
            [
                proposal(title=b"  "),
                proposal(title="🌕".encode() * 36),
                proposal(desc=b""),
                proposal(desc=b"x" * 10001),
                proposal(amount=b"1"),
                proposal(amount=None),
                proposal(kind=None),
            ]
        )
    elif mode == "v1":
        items.extend([proposal(owner=a), proposal(kind=None)])
    return [[tx(0, i, item)] for i, item in enumerate(items)], None, lambda h: []


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        for mode in ("beta", "v1", "direct"):
            compare(
                net,
                partial(scenario, mode=mode),
                configure,
                recorded=f"signed-legacy-{mode}",
                version=version,
            )
