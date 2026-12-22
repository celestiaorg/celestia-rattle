"""Compare imported channel receive states, client status and duplicate acknowledgements."""

from receive_tokens import run
from signed_forwarding import data


def test(net, kind, code):
    def customize(g):
        ibc = g["ibc"]
        ch = ibc["channel_genesis"]
        end = ch["channels"][0]
        if kind.startswith("STATE_"):
            end["state"] = kind
        elif kind == "closed-connection":
            ibc["connection_genesis"]["connections"][0]["state"] = "STATE_INIT"
        elif kind == "missing-connection":
            end["connection_hops"] = ["connection-85"]
        elif kind == "client":
            ibc["client_genesis"]["clients"] = []
        elif kind == "frozen":
            ibc["client_genesis"]["clients"][0]["client_state"]["is_frozen"] = True
        elif kind == "acknowledged":
            ch["acknowledgements"][0]["sequence"] = "3"
        else:
            end["ordering"] = "ORDER_ORDERED"
            if kind == "no-sequence":
                ch["recv_sequences"].pop(0)
            else:
                ch["recv_sequences"][0]["sequence"] = kind

    print(net, kind)
    run(net, variants=lambda a, b: [data(a, b)], codes=[code], customize=customize)


def upgrade_boundary(net):
    from protocol import fields, num, msg
    from sync_scenario import seed, reference, serve
    from signed_upgrade_ack import upgrade
    from signed_scenario import values

    baseline = run(net, variants=lambda a, b: [data(a, b)])
    init, first, commit, second, commit2 = [q for q, _, _ in baseline]
    chain = dict(fields(next(fields(init))[1]))[2]
    key = b"channelUpgrades/counterpartyUpgrade/ports/transfer/channels/channel-0"
    for start, code in [(2, 13), (3, 13), (4, 0)]:
        raw = upgrade(b"connection-4", order=1)
        raw = raw[: -len(num(3, 8))] + num(3, start)
        reqs = seed(
            chain, [init, first, commit], {key: raw}, 9 if net.startswith("v9") else 10
        )
        reqs += [
            second,
            commit2,
            msg(6, msg(2, b"/ibc.core.channel.v1.Query/Channels")),
        ]
        expected = reference(chain, reqs)
        actual = serve(chain, reqs)

        def result(rows):
            return dict(fields(values(next(fields(rows[2]))[1], 2)[0]))

        assert actual == expected, [
            (result(rows).get(3), result(rows).get(6)) for rows in (expected, actual)
        ]
        assert result(expected).get(1, 0) == code


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        upgrade_boundary(net)
        for kind, code in [
            ("STATE_INIT", 5),
            ("STATE_TRYOPEN", 5),
            ("STATE_CLOSED", 5),
            ("STATE_FLUSHING", 0),
            ("STATE_FLUSHCOMPLETE", 0),
            ("missing-connection", 3),
            ("closed-connection", 6),
            ("client", 4),
            ("frozen", 29),
            ("acknowledged", 17),
            ("no-sequence", 11),
            ("2", 21),
            ("3", 0),
            ("4", 0),
        ]:
            test(net, kind, code)
