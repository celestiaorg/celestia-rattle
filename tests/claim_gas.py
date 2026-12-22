"""Retry a signed reward claim after exhausting each individual SDK gas charge."""

from gas_steps import second_block
from protocol import msg
from signed_spend import any_msg, coin
from signed_scenario import compare
from claim_errors import claim, commission
from signed_registration import register
from signed_rewards import operator
from cryptography.hazmat.primitives.asymmetric import ed25519


def run(net, kind):
    paid = kind != "zero"
    validator = make = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    def scenario(a, b, keys, tx, legacy):
        nonlocal make
        delegate = any_msg(
            b"/cosmos.staking.v1beta1.MsgDelegate",
            msg(1, a) + msg(2, validator) + msg(3, coin(500000 if paid else 1)),
        )
        op = validator
        action = claim(a, validator)
        if kind == "commission":
            ed = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
            delegate = register(a, ed)
            op = operator(a)
            action = commission(a)
        deposit = any_msg(
            b"/cosmos.distribution.v1beta1.MsgDepositValidatorRewardsPool",
            msg(1, b) + msg(2, op) + msg(3, coin(900000)),
        )

        def make(gas):
            return tx(0, 1, action, gas=gas)

        items = [tx(0, 0, delegate)]
        if paid:
            items.append(tx(1, 0, deposit))
        return [items, []], [0] * len(items), lambda h: []

    records = compare(net, scenario, configure)
    second_block(net, kind, records, make)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in ("zero", "reward", "commission"):
            run(net, kind)
