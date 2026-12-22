"""Compare re-encoded SDK authorizations, storage gas and follow-up use."""

from protocol import msg, num
from signed_spend import any_msg
from test_bank import send
from signed_scenario import compare
from import_grants import AUTH, SEND
from signed_transfer_auth import TYPE


def scenario(a, b, keys, tx, legacy):
    def grant(kind, data, expiry=b""):
        packed = msg(2, data) + msg(1, kind)
        return any_msg(
            AUTH + b"MsgGrant", msg(1, a) + msg(2, b) + msg(3, expiry + msg(1, packed))
        )

    def execute(n):
        return any_msg(AUTH + b"MsgExec", msg(1, b) + msg(2, send(a, b, n)))

    def limit(s):
        return msg(2, s) + msg(1, b"utia")

    expiry = msg(2, num(2, 0) + num(1, 2000000000))
    generic = grant(AUTH + b"GenericAuthorization", msg(1, SEND.encode()), expiry)
    spend = grant(
        b"/cosmos.bank.v1beta1.SendAuthorization",
        msg(2, b) + msg(1, limit(b"012")),
        expiry,
    )
    stake = grant(
        b"/cosmos.staking.v1beta1.StakeAuthorization",
        num(4, 1) + msg(1, limit(b"+003")),
        expiry,
    )
    allocation = msg(3, limit(b"0x11")) + msg(2, b"channel-0") + msg(1, b"transfer")
    transfer = grant(TYPE, msg(1, allocation))

    def policy(first, second):
        return grant(
            b"/cosmos.staking.v1beta1.StakeAuthorization",
            num(4, 1) + msg(first, msg(1, b"first")) + msg(second, msg(1, b"last")),
        )

    actions = [
        [tx(0, 0, generic)],
        [tx(0, 1, spend)],
        [tx(1, 0, execute(11)), tx(1, 1, execute(10))],
        [tx(0, 2, stake)],
        [tx(0, 3, transfer)],
        [tx(0, 4, policy(2, 3))],
        [tx(0, 5, policy(3, 2))],
        [tx(0, 6, policy(2, 2))],
    ]

    def probes(h):
        return [
            msg(
                6,
                msg(2, b"/cosmos.authz.v1beta1.Query/GranterGrants")
                + msg(1, msg(1, a)),
            )
        ]

    return actions, [0, 0, 5, 0, 0, 0, 0, 0, 0], probes


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
