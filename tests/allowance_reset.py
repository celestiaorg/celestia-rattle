"""Canonical allowance storage and resets at the same block timestamp."""

from protocol import msg
from signed_scenario import compare
from signed_allowances import pack
from signed_spend import coin
from test_bank import send


def run(net, depth):
    def scenario(a, b, keys, tx, legacy):
        target = b"/cosmos.bank.v1beta1.MsgSend"
        # Omitted period, balance and reset time have Go defaults.
        period = pack(
            b"PeriodicAllowance", msg(1, msg(1, coin(30000))) + msg(3, coin(10000))
        )
        for _ in range(depth):
            period = pack(b"AllowedMsgAllowance", msg(1, period) + msg(2, target))
        grant = pack(b"MsgGrantAllowance", msg(1, a) + msg(2, b) + msg(3, period))

        def spend(i):
            return tx(1, i, send(b, a, 1), granter=a)

        def probe(h):
            return [
                msg(
                    6,
                    msg(1, msg(1, b))
                    + msg(2, b"/cosmos.feegrant.v1beta1.Query/Allowances"),
                )
            ]

        return (
            [
                [tx(0, 0, grant)],
                [spend(0), spend(1)],
                [spend(2)],
                [tx(1, 3, send(b, a, 1))],
            ],
            [0] * 5,
            probe,
        )

    compare(net, scenario)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for depth in range(3):
            run(net, depth)
