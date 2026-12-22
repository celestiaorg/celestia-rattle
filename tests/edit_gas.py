"""Signed description edits, nullable gogoproto fields and storage metering."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from gas_steps import second_block
from signed_scenario import compare
from signed_registration import register
from signed_rewards import operator
from protocol import msg
from signed_spend import any_msg


def edit(a, extra=b"", name=b"new validator", upper=False):
    op = operator(a)
    return any_msg(
        b"/cosmos.staking.v1beta1.MsgEditValidator",
        msg(1, msg(1, name)) + msg(2, op.upper() if upper else op) + extra,
    )


def run(net, kind):
    make = None

    def scenario(a, b, keys, tx, legacy):
        nonlocal make
        pub = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        start = [tx(0, 0, register(a, pub))]
        if kind == "errors":
            start.append(tx(1, 0, edit(b)))
            actions = [
                edit(a, msg(4), b""),
                edit(a, msg(4)),
                edit(a, msg(3)),
                edit(a, msg(3) + msg(4, b"0")),
                edit(a, msg(3, b"-1")),
                edit(a, msg(4, b"1")),
                edit(a, msg(4, b"1001")),
                edit(a, msg(3, b"100000000000000000")),
                edit(a, msg(4, b"4"), upper=True),
            ]
            return (
                [start, [tx(0, i, t) for i, t in enumerate(actions, 1)]],
                [0, 3, 18, 111222, 111222, 18, 18, 17, 16, 12, 0],
                lambda h: [],
            )

        def make(gas):
            return tx(0, 1, edit(a, msg(4, b"3")), gas=gas)

        return [start, []], [0], lambda h: []

    records = compare(net, scenario)
    if kind != "errors":
        second_block(net, kind, records, make, limit=45000)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in ("errors", "edit"):
            run(net, kind)
