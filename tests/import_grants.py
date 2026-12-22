"""Use preloaded SDK grants from InitChain and inspect expiration indexes."""

from datetime import datetime, timezone
from signed_scenario import compare
from signed_spend import any_msg
from signed_check import bech32
from signed_rewards import operator
from protocol import msg

AUTH = b"/cosmos.authz.v1beta1."
SEND = "/cosmos.bank.v1beta1.MsgSend"


def when(sec):
    return datetime.fromtimestamp(sec, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check(net):
    start = 1791955755 if net == "empty" else 1792048738
    validators = []

    def configure(g, a, b):
        val = g["genutil"]["gen_txs"][0]["body"]["messages"][0]["validator_address"]
        validators.append(val.encode())

        def grant(auth, expiry=None):
            return dict(
                granter=a.decode(),
                grantee=b.decode(),
                authorization=auth,
                expiration=expiry,
            )

        def generic(url):
            return {"@type": "/cosmos.authz.v1beta1.GenericAuthorization", "msg": url}

        g["authz"]["authorization"] = [
            grant(generic(SEND), when(start - 1)),
            grant(generic(SEND), when(start + 6)),
            grant(
                generic("/cosmos.distribution.v1beta1.MsgSetWithdrawAddress"),
                when(start + 6),
            ),
            grant(
                {
                    "@type": "/cosmos.bank.v1beta1.SendAuthorization",
                    "spend_limit": [
                        {"denom": "atom", "amount": "11"},
                        {"denom": "utia", "amount": "19"},
                    ],
                    "allow_list": [b.decode()],
                },
                when(start + 100),
            ),
            grant(
                {
                    "@type": "/cosmos.staking.v1beta1.StakeAuthorization",
                    "max_tokens": {"denom": "utia", "amount": "100"},
                    "allow_list": {"address": [val]},
                    "authorization_type": "AUTHORIZATION_TYPE_DELEGATE",
                }
            ),
        ]

    def scenario(a, b, keys, tx, legacy):
        def wrap(item):
            return any_msg(AUTH + b"MsgExec", msg(1, b) + msg(2, item))

        def coin(d, n):
            return msg(1, d) + msg(2, str(n).encode())

        def execute(n, atom=0, to=b):
            body = msg(1, a) + msg(2, to)
            if atom:
                body += msg(3, coin(b"atom", atom))
            return wrap(any_msg(SEND.encode(), body + msg(3, coin(b"utia", n))))

        def delegate(n, addr=validators[0]):
            return wrap(
                any_msg(
                    b"/cosmos.staking.v1beta1.MsgDelegate",
                    msg(1, a) + msg(2, addr) + msg(3, coin(b"utia", n)),
                )
            )

        items = [
            execute(7, 3),
            execute(13),
            execute(1, 9),
            execute(1, 0, bech32(bytes(20))),
            execute(12, 8),
            delegate(101),
            delegate(1, operator(b)),
            delegate(35),
            delegate(65),
        ]
        cases = [[], []] + [[tx(1, i, item)] for i, item in enumerate(items)]
        return (
            cases,
            [0, 5, 5, 4, 0, 1, 4, 0, 0],
            lambda h: [
                msg(6, msg(1, data) + msg(2, AUTH + b"Query/" + method))
                for method, data in [
                    (b"GranterGrants", msg(1, a)),
                    (b"GranteeGrants", msg(1, b)),
                    (b"Grants", msg(1, a) + msg(2, b)),
                ]
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for n in ("empty", "v9-empty"):
        check(n)
