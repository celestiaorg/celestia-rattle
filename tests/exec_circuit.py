"""A delegated action must see circuit changes from previous blocks."""

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from test_bank import send

TARGET = b"/cosmos.bank.v1beta1.MsgSend"


def configure(g, a, b):
    g["circuit"]["account_permissions"] = [
        dict(address=a.decode(), permissions=dict(level="LEVEL_SUPER_ADMIN"))
    ]
    g["authz"]["authorization"] = [
        dict(
            granter=b.decode(),
            grantee=a.decode(),
            authorization={
                "@type": "/cosmos.bank.v1beta1.SendAuthorization",
                "spend_limit": [dict(denom="utia", amount="10")],
            },
        )
    ]


def scenario(a, b, keys, tx, legacy):
    def execute(*items):
        return any_msg(
            b"/cosmos.authz.v1beta1.MsgExec",
            msg(1, a) + b"".join(msg(2, item) for item in items),
        )

    def change(trip):
        kind = b"Trip" if trip else b"Reset"
        return any_msg(
            b"/cosmos.circuit.v1.Msg" + kind + b"CircuitBreaker",
            msg(1, a) + msg(2 if trip else 3, TARGET),
        )

    spend = send(b, a, 10)
    actions = [
        change(True),
        execute(spend),
        execute(change(False), spend, spend),
        execute(spend),
        execute(change(False), spend),
        execute(spend),
    ]
    probes = [
        msg(6, msg(2, b"/cosmos.circuit.v1.Query/DisabledList")),
        msg(
            6, msg(1, msg(1, a)) + msg(2, b"/cosmos.authz.v1beta1.Query/GranteeGrants")
        ),
    ]
    return (
        [[tx(0, i, action)] for i, action in enumerate(actions)],
        [0, 1, 2, 1, 0, 2],
        lambda h: probes,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
