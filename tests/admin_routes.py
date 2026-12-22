"""Ordinary signers can pay fees but cannot execute privileged actions."""

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    urls = [
        "cosmos.upgrade.v1beta1.MsgSoftwareUpgrade",
        "cosmos.upgrade.v1beta1.MsgCancelUpgrade",
        "cosmos.gov.v1.MsgUpdateParams",
        "cosmos.staking.v1beta1.MsgUpdateParams",
        "cosmos.consensus.v1.MsgUpdateParams",
        "cosmos.bank.v1beta1.MsgSetSendEnabled",
        "cosmos.bank.v1beta1.MsgUpdateParams",
        "cosmos.auth.v1beta1.MsgUpdateParams",
        "cosmos.distribution.v1beta1.MsgUpdateParams",
        "cosmos.slashing.v1beta1.MsgUpdateParams",
        "celestia.minfee.v1.MsgUpdateMinfeeParams",
        "celestia.blob.v1.MsgUpdateBlobParams",
    ]
    privileged = [any_msg(b"/" + u.encode(), msg(1, a)) for u in urls]
    raw = [tx(0, max(0, i - 2), t) for i, t in enumerate(privileged)]

    def probe(h):
        if h != 1:
            return []
        return [q for t in raw for q in [*queries(t), msg(8, msg(1, t))]]

    return (
        [[], raw + [tx(0, len(raw) - 2, send(a, b, 1))]],
        [1, 1] + [13] * 5 + [1, 13, 13, 4, 4, 0],
        probe,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
