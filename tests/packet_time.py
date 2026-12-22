"""Packet height and timestamp checks precede proof verification and no-op detection."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from signed_transfer_errors import configure


def scenario(a, b, keys, tx, legacy):
    def item(recv, rev, h, ts):
        remote = b"channel-8"
        local = b"channel-0"
        p = (
            num(1, 11)
            + msg(2, b"transfer")
            + msg(3, remote if recv else local)
            + msg(4, b"transfer")
            + msg(5, local if recv else remote)
            + msg(6, b"x")
            + msg(7, num(1, rev) + num(2, h))
            + num(8, ts)
        )
        common = msg(1, p) + msg(2, b"x") + msg(3, num(2, 1))
        if recv:
            return any_msg(b"/ibc.core.channel.v1.MsgRecvPacket", common + msg(4, a))
        return any_msg(
            b"/ibc.core.channel.v1.MsgTimeout", common + num(4, 1) + msg(5, a)
        )

    now = 1750000000000000000
    items = [
        item(True, *v)
        for v in [(0, 1, 0), (0, 1, 1), (0, 0, 1), (9, 10, 1), (1, 0, 0), (1, 1, 0)]
    ] + [
        item(False, *v)
        for v in [
            (0, 2, 0),
            (0, 0, now + 1),
            (1, 0, 0),
            (1, 1, now + 10),
            (0, 1, 0),
            (0, 0, now),
        ]
    ]

    def checks(h):
        if h != 1:
            return []
        return [msg(8, msg(1, tx(0, 0, it))) for it in items]

    return (
        [[], [tx(0, i, it) for i, it in enumerate(items)]],
        [40] * 6 + [39] * 4 + [0, 0],
        checks,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
