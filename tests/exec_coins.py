"""Check SDK NewCoins for delegated sends and rollback of failed spends."""

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg, coin


def scenario(a, b, keys, tx, legacy):
    atom = msg(1, b"atom") + msg(2, b"1")
    invalid = msg(1, b"a") + msg(2, b"1")
    limit = any_msg(
        b"/cosmos.bank.v1beta1.SendAuthorization", msg(1, atom) + msg(1, coin(10))
    )
    grant = any_msg(
        b"/cosmos.authz.v1beta1.MsgGrant", msg(1, a) + msg(2, b) + msg(3, msg(1, limit))
    )
    amounts = [
        [coin(0)],
        [coin(-1)],
        [coin(2), coin(2)],
        [invalid],
        [coin(2), atom],
        [coin(11), atom],
        [atom, coin(10)],
        [coin(1)],
    ]

    def spend(coins):
        send = any_msg(
            b"/cosmos.bank.v1beta1.MsgSend",
            msg(1, a) + msg(2, b) + b"".join(msg(3, c) for c in coins),
        )
        return any_msg(b"/cosmos.authz.v1beta1.MsgExec", msg(1, b) + msg(2, send))

    txs = [tx(1, i, spend(cs)) for i, cs in enumerate(amounts)]
    return (
        [[tx(0, 0, grant)], txs],
        [0, 10, 111222, 111222, 111222, 10, 5, 0, 2],
        lambda h: [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
