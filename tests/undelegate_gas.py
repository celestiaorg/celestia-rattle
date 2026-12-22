"""Exercise partial and complete unbonding, invalid requests, and queue limits."""

from gas_steps import second_block
from delegate_gas import delegate
from signed_scenario import compare
from protocol import msg
from signed_spend import any_msg


def unbond(a, op, n, denom=b"utia"):
    return any_msg(
        b"/cosmos.staking.v1beta1.MsgUndelegate",
        msg(1, a) + msg(2, op) + msg(3, msg(1, denom) + msg(2, str(n).encode())),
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
        initial = tx(0, 0, delegate(a, op, 500000))
        if kind == "errors":
            items = [
                unbond(a, op, 500001),
                unbond(a, op, 0),
                unbond(a, op, -1),
                unbond(a, op, 1, b"atom"),
                unbond(a, a, 5),
                unbond(a, op.upper(), 1),
                unbond(a, op, 1),
            ]
            return (
                [
                    [initial, tx(1, 0, unbond(b, op, 1))],
                    [tx(0, i, t) for i, t in enumerate(items, 1)],
                ],
                [0, 19, 18, 18, 18, 18, 7, 0, 27],
                lambda h: [],
            )

        def make(gas):
            return tx(0, 1, unbond(a, op, 500000 if kind == "full" else 123), gas=gas)

        return [[initial], []], [0], lambda h: []

    records = compare(net, scenario, configure)
    if kind != "errors":
        second_block(net, kind, records, make)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in ("errors", "partial", "full"):
            run(net, kind)
