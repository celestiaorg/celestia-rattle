"""Use signed grants whose limits exceed the bank's native amount width."""

from protocol import msg, num
from import_grants import AUTH
from signed_allowances import pack
from signed_scenario import compare
from signed_spend import any_msg, coin
from test_bank import send

MAX = 2**256 - 1


def run(net):
    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()

    validator = None

    def scenario(a, b, keys, tx, legacy):
        def grant(url, body):
            return any_msg(
                AUTH + b"MsgGrant",
                msg(1, a) + msg(2, b) + msg(3, msg(1, any_msg(url, body))),
            )

        def spend(*limits):
            return grant(
                b"/cosmos.bank.v1beta1.SendAuthorization",
                b"".join(msg(1, v) for v in limits),
            )

        def execute(action):
            return any_msg(AUTH + b"MsgExec", msg(1, b) + msg(2, action))

        def stake(n):
            return grant(
                b"/cosmos.staking.v1beta1.StakeAuthorization",
                msg(1, coin(n)) + msg(2, b"") + num(4, 1),
            )

        delegate = any_msg(
            b"/cosmos.staking.v1beta1.MsgDelegate",
            msg(1, a) + msg(2, validator) + msg(3, coin(50)),
        )

        def sponsor(allowance):
            return pack(b"MsgGrantAllowance", msg(1, a) + msg(2, b) + msg(3, allowance))

        basic = pack(b"BasicAllowance", msg(1, coin(MAX)))
        period = pack(
            b"PeriodicAllowance", msg(1, msg(1, coin(MAX))) + msg(3, coin(2**128))
        )
        revoke = pack(b"MsgRevokeAllowance", msg(1, a) + msg(2, b))
        atom = msg(1, b"atom") + msg(2, b"2")
        steps = [
            [tx(0, 0, spend(coin(MAX)))],
            [tx(1, 0, execute(send(a, b, 17)))],
            [tx(0, 1, spend(coin(10), coin(20)))],
            [tx(1, 1, execute(send(a, b, 29)))],
            [tx(0, 2, spend(coin(10), atom))],
            [tx(1, 2, execute(send(a, b, 1)))],
            [tx(0, 3, spend(coin(MAX), coin(1)))],
            [tx(1, 3, execute(send(a, b, 1)))],
            [tx(0, 4, stake(2**160))],
            [tx(1, 4, execute(delegate))],
            [tx(0, 5, sponsor(basic))],
            [tx(1, 5, send(b, a, 9), granter=a)],
            [tx(0, 6, revoke), tx(0, 7, sponsor(period))],
            [tx(1, 6, send(b, a, 11), granter=a)],
        ]

        def probe(h):
            return [
                msg(6, msg(2, path) + msg(1, msg(1, addr)))
                for path, addr in [
                    (b"/cosmos.authz.v1beta1.Query/GranterGrants", a),
                    (b"/cosmos.feegrant.v1beta1.Query/Allowances", b),
                ]
            ]

        return steps, [0] * 5 + [111222, 0, 111222] + [0] * 7, probe

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
