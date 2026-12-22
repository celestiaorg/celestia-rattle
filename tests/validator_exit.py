"""Remove an unbonded validator, including commission and failed redelegation."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from gas_steps import second_block
from undelegate_gas import unbond
from redelegate_gas import move
from signed_scenario import compare
from signed_registration import register
from signed_rewards import operator
from protocol import msg
from signed_spend import any_msg, coin


def run(net, kind):
    op = make = None

    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    def scenario(a, b, keys, tx, legacy):
        nonlocal make
        pub = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        src = operator(a)
        start = [tx(0, 0, register(a, pub))]
        if kind == "paid":
            deposit = any_msg(
                b"/cosmos.distribution.v1beta1.MsgDepositValidatorRewardsPool",
                msg(1, b) + msg(2, src) + msg(3, coin(500009)),
            )
            start.append(tx(1, 0, deposit))

        def make(gas):
            action = move(a, src, op, 1000) if kind == "move" else unbond(a, src, 1000)
            return tx(0, 1, action, gas=gas)

        return (
            [start, [make(300000)] if kind == "move" else []],
            [0] * len(start) + ([3] if kind == "move" else []),
            lambda h: [],
        )

    records = compare(net, scenario, configure)
    if kind != "move":
        second_block(net, kind, records, make)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in ("move", "zero", "paid"):
            run(net, kind)
