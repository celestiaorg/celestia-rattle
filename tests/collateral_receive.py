"""Redeem Warp collateral to padded and full-width addresses."""

from import_hyper import token, mid, mailbox
from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from signed_warp import deliver, identifier
from wide_warp import setup, N


def scenario(a, b, keys, tx, legacy):
    create = any_msg(
        b"/hyperlane.core.interchain_security.v1.MsgCreateNoopIsm", msg(1, a)
    )
    select = any_msg(
        b"/hyperlane.warp.v1.MsgSetToken",
        msg(1, a) + msg(2, token.encode()) + msg(4, identifier(b"router_ism", 0, 8)),
    )

    def pay(n, recipient):
        packet = (
            b"\x03"
            + bytes(4)
            + (1).to_bytes(4)
            + bytes.fromhex(mid[2:])
            + (100).to_bytes(4)
            + bytes.fromhex(token[2:])
            + recipient.rjust(32, b"\0")
            + n.to_bytes(32)
        )
        return deliver(a, mailbox.encode(), packet)

    padded = bytes(range(20))
    full = b"x" * 12 + padded
    items = [pay(N + 1, padded), pay(7, full), pay(N - 7, padded), pay(1, full)]
    return (
        [[tx(0, 0, create, select)]]
        + [[tx(0, i, item)] for i, item in enumerate(items, 1)],
        [0, 1, 0, 0, 1],
        lambda h: [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, setup)
