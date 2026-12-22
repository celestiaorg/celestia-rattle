"""Signed redelegation from a bonded validator into a new validator."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from gas_steps import second_block
from delegate_gas import delegate
from signed_scenario import compare
from signed_registration import register
from signed_rewards import operator
from protocol import msg
from signed_spend import any_msg


def move(a, src, dst, n, denom=b"utia"):
    return any_msg(
        b"/cosmos.staking.v1beta1.MsgBeginRedelegate",
        msg(1, a)
        + msg(2, src)
        + msg(3, dst)
        + msg(4, msg(1, denom) + msg(2, str(n).encode())),
    )


def run(net, kind):
    op = make = None

    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        g["staking"]["params"]["max_entries"] = 1

    def scenario(a, b, keys, tx, legacy):
        nonlocal make
        pub = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        dst = operator(b)
        start = [tx(0, 0, delegate(a, op, 500000)), tx(1, 0, register(b, pub))]
        if kind == "errors":
            items = [
                move(a, op, dst, 0),
                move(a, op, dst, -1),
                move(a, op, dst, 500001),
                move(a, op, dst, 1, b"atom"),
                move(a, a, dst, 1),
                move(a, op, a, 1),
                move(a, op, op, 1),
                move(a, op, operator(a), 1),
                move(a, operator(a), dst, 1),
                move(a, dst, op, 1),
                move(a, op.upper(), dst.upper(), 200000),
                move(a, op, dst, 1),
                move(a, dst, op, 1),
            ]
            return (
                [start, [tx(0, i, t) for i, t in enumerate(items, 1)]],
                [0, 0, 18, 18, 18, 18, 7, 7, 29, 31, 3, 19, 0, 33, 32],
                lambda h: [],
            )

        def make(gas):
            return tx(
                0, 1, move(a, op, dst, 500000 if kind == "full" else 123), gas=gas
            )

        return [start, []], [0, 0], lambda h: []

    records = compare(net, scenario, configure)
    if kind != "errors":
        second_block(net, kind, records, make)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in ("errors", "partial", "full"):
            run(net, kind)
