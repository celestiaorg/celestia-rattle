"""Signed circuit breaker gas, malformed grants and partial batch rollback."""

from gas_steps import isolated
from protocol import msg, num
from signed_rewards import operator
from signed_spend import any_msg

SEND = b"/cosmos.bank.v1beta1.MsgSend"
MULTI = b"/cosmos.bank.v1beta1.MsgMultiSend"
PREFIX = b"/cosmos.circuit.v1.Msg"


def configure(g, a, b):
    g["circuit"]["account_permissions"] = [
        {"address": a.decode(), "permissions": {"level": "LEVEL_SUPER_ADMIN"}}
    ]
    g["circuit"]["disabled_type_urls"] = [MULTI.decode()]


def run(net):
    a, b, check = isolated(net, configure)

    def grant(who, permissions):
        return any_msg(
            PREFIX + b"AuthorizeCircuitBreaker",
            msg(1, a)
            + msg(2, who)
            + (msg(3, permissions) if permissions is not None else b""),
        )

    def toggle(trip, *urls):
        return any_msg(
            PREFIX + (b"Trip" if trip else b"Reset") + b"CircuitBreaker",
            msg(1, a) + b"".join(msg(2 if trip else 3, url) for url in urls),
        )

    perms = num(1, 1) + msg(2, SEND)
    for who in (b"", b"bad"):
        assert check("bad grantee", [grant(who, perms)])[1] == 1
    # celestia-app v9.0.8, v10.6.0 and v11.0.3 return ErrLogic.
    check("other prefix", [grant(operator(b), perms)], go={1: 35, 6: 63788, 8: b"sdk"})
    assert check("nil permissions", [grant(b, None)])[1] == 18
    assert check("empty permissions", [grant(b, b"")]).get(1, 0) == 0
    count = 0
    for kind, item, code in [
        ("grant", grant(b, perms), 0),
        ("reordered", grant(b, msg(2, SEND) + num(1, 1)), 0),
        ("trip", toggle(True, SEND), 0),
        ("reset", toggle(False, MULTI), 0),
        ("rollback", toggle(True, SEND, MULTI), 1),
    ]:
        limit = 60000
        while True:
            result = check(kind, [item], limit)
            count += 1
            if result.get(1) != 11:
                assert result.get(1, 0) == code
                break
            assert limit < result[6] < 300000
            limit = result[6]
    print(net, count, "circuit boundaries")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
