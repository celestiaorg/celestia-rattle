"""Deposit into a validator's reward pool, including commissions and rollback."""

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from signed_rewards import operator
from simulate_devnets import queries
from test_bank import send


def run(net):
    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    def scenario(a, b, keys, tx, legacy):
        def deposit(who=op, coins=((b"utia", 37),)):
            body = (
                msg(1, a)
                + msg(2, who)
                + b"".join(
                    msg(
                        3, msg(1, d) + msg(2, str(n).encode() if n is not None else b"")
                    )
                    for d, n in coins
                )
            )
            return any_msg(
                b"/cosmos.distribution.v1beta1.MsgDepositValidatorRewardsPool", body
            )

        single = deposit()
        many = deposit(coins=((b"atom", 13), (b"utia", 201)))
        missing = deposit(operator(b))
        items = [
            [single],
            [many],
            [single, missing],
            [deposit(b"bad")],
            [deposit(a)],
            [missing],
            [send(a, b, 2), single],
            [single, many],
            [deposit(coins=())],
            [deposit(coins=((b"utia", 0),))],
            [deposit(coins=((b"utia", -1),))],
            [deposit(coins=((b"u", 5),))],
            [deposit(coins=((b"utia", 1), (b"atom", 1)))],
            [deposit(coins=((b"utia", 1), (b"utia", 2)))],
            [deposit(coins=((b"utia", None),))],
            [deposit(coins=((b"utia", 1000001),))],
            [deposit(coins=((b"utia", "012"),))],
        ]
        raw = [tx(0, i, *parts) for i, parts in enumerate(items)]

        def probe(h):
            qs = [
                msg(
                    6,
                    msg(1, msg(1, op))
                    + msg(2, b"/cosmos.distribution.v1beta1.Query/" + name),
                )
                for name in [b"ValidatorCommission", b"ValidatorOutstandingRewards"]
            ]
            if h <= len(raw):
                qs.extend(queries(raw[h - 1]))
                qs.append(msg(8, msg(1, raw[h - 1])))
            return qs

        return (
            [[]] + [[t] for t in raw],
            [0, 0, 3, 1, 35, 3, 0, 0, 0] + [10] * 5 + [111222, 5, 0],
            probe,
        )

    op = None
    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
