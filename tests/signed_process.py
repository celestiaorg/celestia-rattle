"""Signed inbound Hyperlane delivery, failed message rollback and Warp payload versions."""

from protocol import msg
from signed_spend import any_msg
from signed_warp import check, setup_warp, deliver


def scenario(a, b, keys, tx, identifier, call, legacy):
    init, create, enroll, p, mailbox, _ = setup_warp(a, keys, identifier, call)

    def raw(packet, metadata=b"0x"):
        return any_msg(
            b"/hyperlane.core.v1.MsgProcessMessage",
            msg(1, mailbox) + msg(2, a) + msg(3, metadata) + msg(4, packet),
        )

    def receive(packet):
        return deliver(a, mailbox, packet)

    items = [
        raw(b"0xrr"),
        raw(b"0x"),
        raw(b"01", b"zz"),
        receive(b"x"),
        receive(b"\x04" + p[1:]),
        deliver(a, identifier(b"hyperlane", 0, 77), p),
        receive(p[:41] + bytes(4) + p[45:]),
        receive(p[:5] + bytes(4) + p[9:]),
        receive(p[:9] + bytes(32) + p[41:]),
        receive(p[:-1]),
        receive(p + b"data"),
        raw(p.hex().encode()),
        receive(p),
        receive(p[:45] + bytes(32) + p[77:]),
        receive(p[:76] + b"\x01" + p[77:]),
    ]
    cases = [[tx(0, 0, *init)], [tx(0, 1, create, enroll)]] + [
        [tx(0, i, item)] for i, item in enumerate(items, 2)
    ]
    return cases, [0, 0] + [1] * 10 + [int(legacy), 0, 1, 1, 2], lambda h: []


if __name__ == "__main__":
    for net in ["empty", "v9-empty"]:
        check(net, scenario)
