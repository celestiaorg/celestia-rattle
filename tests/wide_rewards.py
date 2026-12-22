"""Compare large accrued rewards, historical ratios, and repeated withdrawals."""

from signed_scenario import compare
from protocol import msg
from signed_spend import any_msg, coin
from distribution_queries import routes


def run(net, amount):
    validator = None
    methods = []

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        methods.extend(list(routes(g))[:3])
        g["bank"]["balances"][-1]["coins"][-1]["amount"] = str(amount + 1000000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + amount)

    def scenario(a, b, keys, tx, legacy):
        delegate = any_msg(
            b"/cosmos.staking.v1beta1.MsgDelegate",
            msg(1, a) + msg(2, validator) + msg(3, coin(500000)),
        )
        withdraw = any_msg(
            b"/cosmos.distribution.v1beta1.MsgWithdrawDelegatorReward",
            msg(1, a) + msg(2, validator),
        )

        def probe(h):
            checks = methods + [
                ("ValidatorCommission", msg(1, validator)),
                ("ValidatorOutstandingRewards", msg(1, validator)),
                ("CommunityPool", b""),
                ("DelegationRewards", msg(1, a) + msg(2, validator)),
                ("DelegationTotalRewards", msg(1, a)),
            ]
            return [
                msg(
                    6,
                    msg(2, b"/cosmos.distribution.v1beta1.Query/" + method.encode())
                    + msg(1, body),
                )
                for method, body in checks
            ]

        return (
            [[tx(0, 0, delegate)], [], [tx(0, 1, withdraw)], [], [tx(0, 2, withdraw)]],
            [0, 0, 0],
            probe,
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for amount in (2**129, 2**150, 2**180, 2**220, 2**254):
            run(net, amount)
