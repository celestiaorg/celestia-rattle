"""Walk storage gas boundaries while crediting a validator and a community pool."""

from gas_steps import isolated
from protocol import msg
from signed_spend import any_msg


def run(net):
    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    op = None
    a, b, check = isolated(net, configure)
    coin = msg(1, b"utia") + msg(2, b"543")
    deposit = any_msg(
        b"/cosmos.distribution.v1beta1.MsgDepositValidatorRewardsPool",
        msg(1, a) + msg(2, op) + msg(3, coin),
    )
    community = any_msg(
        b"/cosmos.distribution.v1beta1.MsgFundCommunityPool", msg(1, coin) + msg(2, a)
    )
    for title, t in [("community", community), ("validator", deposit)]:
        limit = 60000
        for i in range(100):
            r = check(title, [t], limit)
            if r.get(1) != 11:
                assert r.get(1, 0) == 0, r.get(3)
                print(net, title, i + 1, "boundaries", r[6])
                break
            assert limit < r[6] < 300000
            limit = r[6]
        else:
            raise AssertionError("no success")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
