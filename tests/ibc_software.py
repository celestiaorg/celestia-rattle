"""IBC software upgrade validation before and after circuit breaker activation."""

from admin_routes import enabled
from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy, disabled=False):
    tm = any_msg(b"/ibc.lightclients.tendermint.v1.ClientState", b"")
    localhost = any_msg(b"/ibc.lightclients.localhost.v2.ClientState", b"")
    name = msg(1, b"v12")
    good = name + num(3, 400)

    def upgrade(who=a, client=tm, plan=good):
        raw = msg(1, plan) + (msg(2, client) if client else b"") + msg(3, who)
        return tx(0, 0, any_msg(b"/ibc.core.client.v1.MsgIBCSoftwareUpgrade", raw))

    raw = [
        upgrade(who=b"bad"),
        upgrade(client=None),
        upgrade(client=localhost),
        upgrade(plan=b""),
        upgrade(plan=name),
        upgrade(plan=name + num(3, 2**64 - 1)),
        upgrade(plan=name + msg(2, num(1, 5)) + num(3, 4)),
        upgrade(),
    ]

    def probes(h):
        if h != 1:
            return []
        return [q for t in raw for q in [*queries(t), msg(8, msg(1, t))]]

    return (
        [[], raw + [tx(0, int(not disabled), send(a, b, 1))]],
        [5, 14, 25, 18, 18, 18, 18, 1 if disabled else 2, 0],
        probes,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, enabled)
        compare(net, lambda *args: scenario(*args, disabled=True))
