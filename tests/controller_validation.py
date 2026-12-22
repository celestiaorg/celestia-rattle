"""Registered ICA controller messages undergo validation before routing fails."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from test_bank import send

PREFIX = b"/ibc.applications.interchain_accounts.controller.v1.Msg"


def scenario(a, b, keys, tx, legacy):
    register = PREFIX + b"RegisterInterchainAccount"
    sendtx = PREFIX + b"SendTx"
    update = PREFIX + b"UpdateParams"
    connection = msg(2, b"connection-0")
    owner = msg(1, a)
    base = owner + connection
    packet = num(1, 1) + msg(2, b"ok")
    body = base + msg(3, packet)
    valid = body + num(4, 1)
    items = [
        (register, owner, 2),
        (register, connection, 5),
        (register, msg(1, b"x" * 2049) + connection, 5),
        (register, base, 6),
        (sendtx, base, 6),
        (sendtx, base + msg(3, num(1, 1)), 6),
        (sendtx, base + msg(3, packet + msg(3, b"x" * 32769)), 6),
        (sendtx, body, 8),
        (sendtx, valid, 6),
        (update, msg(1, b"bad"), 5),
        (update, owner, 6),
    ]
    candidates = [tx(0, 0, any_msg(url, data)) for url, data, _ in items]
    good = tx(0, 0, send(a, b, 1))
    return (
        [[], candidates + [good]],
        [code for _, _, code in items] + [0],
        lambda h: [msg(8, msg(1, t)) for t in candidates] if h == 1 else [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
