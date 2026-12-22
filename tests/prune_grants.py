"""Combine explicit 75-item pruning with the end-block expiry sweep."""

from import_grants import when, SEND, AUTH
from import_allowances import PREFIX
from protocol import msg, num
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg


def run(net, count, exhaust=False):
    start = 1791955755 if net == "empty" else 1792048738

    def configure(g, a, b):
        grants = g["authz"]["authorization"] = []
        fees = g["feegrant"]["allowances"] = []
        for i in range(count + 1):
            t = when(start + (600 if i == count else 5))
            pair = dict(
                granter=a.decode(),
                grantee=bech32((i + 101).to_bytes(20, "big")).decode(),
            )
            grants.append(
                dict(
                    **pair,
                    expiration=t,
                    authorization={
                        "@type": AUTH.decode() + "GenericAuthorization",
                        "msg": SEND,
                    },
                )
            )
            fees.append(
                dict(
                    **pair,
                    allowance={"@type": PREFIX + "BasicAllowance", "expiration": t},
                )
            )

    def scenario(a, b, keys, tx, legacy):
        az = any_msg(AUTH + b"MsgPruneExpiredGrants", msg(1, a))
        fg = any_msg(PREFIX.encode() + b"MsgPruneAllowances", msg(1, a))

        def query(h):
            page = msg(1, a) + msg(2, num(3, 400) + num(4, 1))
            return [
                msg(6, msg(1, page) + msg(2, path))
                for path in (
                    AUTH + b"Query/GranterGrants",
                    PREFIX.encode() + b"Query/AllowancesByGranter",
                )
            ]

        attempts = []
        if exhaust:
            for gas in [64001, 70000, 80000, 120000, 156789, 199999]:
                for action in [az, fg]:
                    attempts.append(tx(0, len(attempts), action, gas=gas))
        n = len(attempts)
        attempts.extend([tx(0, n, az), tx(0, n + 1, fg)])
        return [[], attempts, [], []], [11] * n + [0, 0], query

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for count in (1, 2, 74, 75, 76, 274, 275, 276):
            run(net, count)
        run(net, 276, True)
