"""Check proposal validation order, coin errors and nested signer rejection."""

from protocol import msg, num
from signed_gov import configure
from signed_scenario import compare
from signed_spend import any_msg, coin
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    initial = (coin(100000),)
    ordinary = (send(a, b, 1),)

    def submit(
        metadata=b"note",
        title=b"title",
        summary=b"summary",
        coins=initial,
        actions=ordinary,
    ):
        return any_msg(
            b"/cosmos.gov.v1.MsgSubmitProposal",
            b"".join(msg(1, item) for item in actions)
            + b"".join(msg(2, c) for c in coins)
            + msg(3, a)
            + msg(4, metadata)
            + msg(5, title)
            + msg(6, summary),
        )

    actions = [
        submit(b"", actions=[]),
        submit(b"x" * 256),
        submit(title=b"y" * 256),
        submit(summary=b"z" * 10201),
        submit(b"x" * 256, summary=b"z" * 10201),
        submit(summary=b"z" * 10201, title=b"y" * 256),
        submit(b"x" * 256, coins=(coin(1),)),
        submit(actions=[send(a, b, 1)]),
    ]
    for coins in [
        (coin(0),),
        (coin(-1),),
        (coin(10000), coin(90000)),
        (msg(1, b"utia"),),
        (msg(1, b"a") + msg(2, b"2"),),
    ]:
        actions.extend(
            [
                submit(coins=coins),
                any_msg(
                    b"/cosmos.gov.v1.MsgDeposit",
                    num(1, 3) + msg(2, a) + b"".join(msg(3, c) for c in coins),
                ),
            ]
        )
    for url, body in [
        (b"/cosmos.staking.v1beta1.MsgDelegate", msg(1, a)),
        (b"/cosmos.gov.v1.MsgVote", msg(2, a)),
        (b"/cosmos.bank.v1beta1.MsgMultiSend", b""),
        (b"/cosmos.bank.v1beta1.MsgMultiSend", msg(1, msg(1, a)) + msg(1, msg(1, b))),
        (b"/cosmos.bank.v1beta1.MsgSend", msg(1, b"bad")),
    ]:
        actions.append(submit(actions=[any_msg(url, body)]))
    return (
        [[tx(0, max(0, i - 1), item) for i, item in enumerate(actions)]],
        [
            18,
            15,
            15,
            22,
            15,
            22,
            15,
            13,
            10,
            10,
            10,
            10,
            10,
            10,
            111222,
            111222,
            10,
            10,
            13,
            13,
            13,
            13,
            1,
        ],
        lambda h: [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
