"""Walk signed grant creation, expiry queue updates and removal one charge at a time."""

from gas_steps import isolated
from protocol import msg, num
from signed_allowances import pack
from signed_check import bech32
from signed_spend import any_msg
from import_grants import when
from test_bank import send as transfer


def run(net):
    def configure(g, a, b):
        g["authz"]["authorization"] = [
            dict(
                granter=b.decode(),
                grantee=a.decode(),
                expiration=when(2000000000),
                authorization={
                    "@type": "/cosmos.bank.v1beta1.SendAuthorization",
                    "spend_limit": [{"amount": "15", "denom": "utia"}],
                    "allow_list": [b.decode(), a.decode()],
                },
            )
        ]

    a, b, check = isolated(net, configure)
    dest = bech32(bytes([53]) * 20)
    pair = msg(1, a) + msg(2, dest)
    prefix = b"/cosmos.authz.v1beta1."
    send = b"/cosmos.bank.v1beta1.MsgSend"
    auth = any_msg(prefix + b"GenericAuthorization", msg(1, send))

    def grant(sec):
        body = msg(1, auth) + msg(2, num(1, sec))
        return any_msg(prefix + b"MsgGrant", pair + msg(3, body))

    revoke = any_msg(prefix + b"MsgRevoke", pair + msg(3, send))
    basic = pack(b"BasicAllowance", msg(2, num(1, 2000000000)))
    sponsor = pack(b"MsgGrantAllowance", pair + msg(3, basic))
    remove = pack(b"MsgRevokeAllowance", pair)
    execute = any_msg(
        prefix + b"MsgExec",
        msg(1, a) + msg(2, transfer(b, a, 5)) + msg(2, transfer(b, a, 10)),
    )
    for title, items in [
        ("execute", [execute]),
        ("allowance", [sponsor, remove]),
        ("authorization", [grant(2000000000), grant(2000000001), revoke]),
    ]:
        limit = 60000
        for i in range(120):
            r = check(title, items, limit)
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
