"""Apply distribution hooks in genesis transaction order."""

from protocol import msg
from signed_spend import any_msg, coin
from genesis_transfers import coins, run


def cases(sender, recipient, create):
    op = create[0]["validator_address"]
    addr = sender.decode()

    def pack(name, data, **kw):
        url = "/cosmos.distribution.v1beta1.Msg" + name
        return ({"@type": url, **kw}, any_msg(url.encode(), data))

    def fund(n):
        return pack(
            "FundCommunityPool",
            msg(1, coin(n)) + msg(2, sender),
            amount=coins(n),
            depositor=addr,
        )

    def deposit(n):
        return pack(
            "DepositValidatorRewardsPool",
            msg(1, sender) + msg(2, op.encode()) + msg(3, coin(n)),
            depositor=addr,
            validator_address=op,
            amount=coins(n),
        )

    withdraw = pack(
        "SetWithdrawAddress",
        msg(1, sender) + msg(2, recipient),
        delegator_address=addr,
        withdraw_address=recipient.decode(),
    )
    claim = pack(
        "WithdrawDelegatorReward",
        msg(1, sender) + msg(2, op.encode()),
        delegator_address=addr,
        validator_address=op,
    )
    commission = pack(
        "WithdrawValidatorCommission", msg(1, op.encode()), validator_address=op
    )
    return [
        ("fund", [[fund(123), create]], True),
        ("twice", [[create, fund(15)], [fund(50)]], True),
        ("address", [[withdraw, create]], True),
        ("deposit", [[create, deposit(37)]], True),
        ("both", [[withdraw, create], [deposit(100), fund(1)]], True),
        ("claim", [[create, deposit(100), claim]], True),
        ("commission", [[create, deposit(100), commission]], True),
        ("redirect", [[create, withdraw, deposit(100), commission, claim]], True),
        ("missing validator", [[deposit(15), create]], False),
        ("missing claim", [[claim, create]], False),
        ("empty commission", [[create, commission]], False),
        ("zero fund", [[create, fund(0)]], False),
        ("zero deposit", [[create, deposit(0)]], False),
        ("overdraw", [[fund(10**17), create]], False),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases)
