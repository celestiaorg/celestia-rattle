"""Use genesis fee allowances in the first block and compare pruning and resets."""

from import_grants import SEND, when
from protocol import msg
from signed_scenario import compare
from signed_check import bech32
from test_bank import send

PREFIX = "/cosmos.feegrant.v1beta1."


def check(net, mode):
    start = 1791955755 if net == "empty" else 1792048738
    third = bech32(bytes([52]) * 20)

    def coin(n):
        return [{"denom": "utia", "amount": str(n)}]

    def allowance(kind, **fields):
        return {"@type": PREFIX + kind + "Allowance", **fields}

    def configure(g, a, b):
        def entry(to, item):
            return dict(granter=a.decode(), grantee=to.decode(), allowance=item)

        basic = dict(spend_limit=coin(30000), expiration=when(start + 600))
        main = allowance("Basic", **basic)
        if mode in ("periodic", "allowed"):
            main = allowance(
                "Periodic",
                basic=basic,
                period="1.5s",
                period_spend_limit=coin(20000),
                period_can_spend=coin(20000),
                period_reset=when(start + 4),
            )
        if mode == "allowed":
            main = allowance("AllowedMsg", allowance=main, allowed_messages=[SEND])
        g["feegrant"]["allowances"] = [entry(b, main)]
        if mode == "new":
            g["feegrant"]["allowances"].append(
                entry(third, allowance("Basic", expiration=when(start + 5)))
            )

    def scenario(a, b, keys, tx, legacy):
        cases = [[tx(1, i, send(b, a, 10), granter=a)] for i in range(3)]
        methods = [
            (b"Allowances", b),
            (b"AllowancesByGranter", a),
            (b"Allowances", third),
        ]
        return (
            cases,
            [0] * 3,
            lambda h: (
                [
                    msg(
                        6,
                        msg(1, msg(1, addr)) + msg(2, PREFIX.encode() + b"Query/" + m),
                    )
                    for m, addr in methods
                ]
                + [
                    msg(
                        6,
                        msg(1, msg(1, src) + msg(2, dst))
                        + msg(2, PREFIX.encode() + b"Query/Allowance"),
                    )
                    for src, dst in [(a, b), (a.upper(), b.upper()), (b, a)]
                ]
            ),
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("basic", "periodic", "allowed", "new"):
            check(net, mode)
