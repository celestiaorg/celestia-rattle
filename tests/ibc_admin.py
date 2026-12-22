"""Direct IBC admin requests fail before fees or at the authority gate."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    def client(name, body):
        return any_msg(b"/ibc.core.client.v1.Msg" + name, body)

    def recover(x=b"07-tendermint-0", y=b"07-tendermint-1", who=a):
        return client(b"RecoverClient", msg(1, x) + msg(2, y) + msg(3, who))

    def channel(
        port=b"transfer", ident=b"channel-0", who=a, order=1, hops=1, version=b"ics20-1"
    ):
        f = num(1, order) + msg(2, b"connection-0") * hops + msg(3, version)
        return any_msg(
            b"/ibc.core.channel.v1.MsgChannelUpgradeInit",
            msg(1, port) + msg(2, ident) + msg(3, f) + msg(4, who),
        )

    def params(module, body, who=a):
        return any_msg(
            b"/ibc.core." + module + b".v1.MsgUpdateParams", msg(1, who) + msg(2, body)
        )

    invalid = [
        (5, recover(who=b"bad")),
        (2, recover(x=b"bad")),
        (2, recover(y=b"bad")),
        (27, recover(y=b"07-tendermint-0")),
        (5, channel(who=b"bad")),
        (6, channel(order=0)),
        (15, channel(hops=2)),
        (24, channel(version=b"")),
        (5, params(b"client", b"", b"bad")),
        (1, params(b"client", msg(1, b"*") * 2)),
        (1, params(b"connection", b"")),
        (35, params(b"channel", b"")),
    ]
    for kind in [b"CreateClient", b"UpdateClient", b"SubmitMisbehaviour"]:
        invalid.append((5, client(kind, msg(3, b"bad"))))
    normal = [
        recover(),
        channel(),
        params(b"client", msg(1, b"*")),
        params(b"channel", msg(1, num(2, 10))),
        params(b"connection", num(1, 10)),
    ]
    raw = [tx(0, 0, t) for _, t in invalid] + [
        tx(0, i, t) for i, t in enumerate(normal)
    ]

    def probe(h):
        return (
            [q for t in raw for q in [*queries(t), msg(8, msg(1, t))]] if h == 1 else []
        )

    return (
        [[], raw + [tx(0, len(normal), send(a, b, 1))]],
        [c for c, _ in invalid] + [2] * len(normal) + [0],
        probe,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
