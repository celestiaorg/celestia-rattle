"""Verify cancellation order, queue rewrites, and gas exhaustion."""

from gas_steps import second_block
from delegate_gas import delegate
from undelegate_gas import unbond
from signed_scenario import compare
from protocol import msg, num
from signed_spend import any_msg


def cancel(a, op, n, height=1, denom=b"utia"):
    return any_msg(
        b"/cosmos.staking.v1beta1.MsgCancelUnbondingDelegation",
        msg(1, a)
        + msg(2, op)
        + msg(3, msg(1, denom) + msg(2, str(n).encode()))
        + num(4, height % 2**64),
    )


def run(net, kind):
    op = make = None

    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    def scenario(a, b, keys, tx, legacy):
        nonlocal make
        start = [
            tx(0, 0, delegate(a, op, 500000)),
            tx(0, 1, unbond(a, op, 500000 if kind == "full" else 200000)),
        ]
        if kind == "errors":
            items = [
                cancel(a, op, 0),
                cancel(a, op, -1),
                cancel(a, op, 1, 0),
                cancel(a, op, 1, -2),
                cancel(a, op, 1, 1, b"atom"),
                cancel(a, op, 1, 2),
                cancel(a, op, 200001),
                cancel(a, a, 1),
                cancel(a, op.upper(), 1),
                cancel(a, op, 199999),
                cancel(a, op, 1),
            ]
            return (
                [start, [tx(0, i, t) for i, t in enumerate(items, 2)]],
                [0, 0, 18, 18, 18, 18, 18, 38, 18, 7, 0, 0, 1],
                lambda h: [],
            )

        def make(gas):
            return tx(0, 2, cancel(a, op, 500000 if kind == "full" else 123), gas=gas)

        return [start, []], [0, 0], lambda h: []

    records = compare(net, scenario, configure)
    if kind != "errors":
        second_block(net, kind, records, make)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in ("errors", "partial", "full"):
            run(net, kind)
