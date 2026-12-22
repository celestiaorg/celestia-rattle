"""Deposit large non-staking coins, then claim a delegator's part."""

from signed_scenario import compare
from signed_spend import any_msg, coin
from protocol import msg
from wide_bank import configure as fund, DENOM
from wide_grants import MAX


def run(net):
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        fund(g, a, b)

    def scenario(a, b, keys, tx, legacy):
        prefix = b"/cosmos.distribution.v1beta1."

        def asset(n):
            return msg(1, DENOM) + msg(2, str(n).encode())

        delegate = any_msg(
            b"/cosmos.staking.v1beta1.MsgDelegate",
            msg(1, b) + msg(2, validator) + msg(3, coin(400000)),
        )
        withdraw = any_msg(
            prefix + b"MsgWithdrawDelegatorReward", msg(1, b) + msg(2, validator)
        )

        def deposit(n):
            return any_msg(
                prefix + b"MsgDepositValidatorRewardsPool",
                msg(1, a) + msg(2, validator) + msg(3, asset(n)),
            )

        community = any_msg(
            prefix + b"MsgFundCommunityPool", msg(1, asset(2**200)) + msg(2, a)
        )

        def probe(h):
            return [
                msg(6, msg(2, prefix + b"Query/" + m) + msg(1, data))
                for m, data in [
                    (b"CommunityPool", b""),
                    (b"ValidatorCommission", msg(1, validator)),
                    (b"ValidatorOutstandingRewards", msg(1, validator)),
                    (b"DelegationRewards", msg(1, b) + msg(2, validator)),
                ]
            ] + [
                msg(
                    6,
                    msg(2, b"/cosmos.bank.v1beta1.Query/Balance")
                    + msg(1, msg(1, who) + msg(2, DENOM)),
                )
                for who in (a, b)
            ]

        return (
            [
                [tx(1, 0, delegate)],
                [tx(0, 0, community)],
                [tx(0, 1, deposit(MAX))],
                [tx(0, 2, deposit(MAX - 2**200))],
                [tx(1, 1, withdraw)],
            ],
            [0, 0, 5, 0, 0],
            probe,
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
