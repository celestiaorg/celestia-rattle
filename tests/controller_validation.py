"""Registered ICA controller messages undergo validation before routing fails."""

from protocol import msg, num
from signed_gov import configure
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


def routed(a, b, keys, tx, legacy):
    from hashlib import sha256

    from signed_check import bech32
    from signed_spend import coin
    from simulate_devnets import queries

    gov = bech32(sha256(b"gov").digest()[:20])

    def register(owner, conn=b"connection-0"):
        return any_msg(
            PREFIX + b"RegisterInterchainAccount", msg(1, owner) + msg(2, conn)
        )

    def execute(*items):
        return any_msg(
            b"/cosmos.authz.v1beta1.MsgExec",
            msg(1, a) + b"".join(msg(2, item) for item in items),
        )

    def propose(item):
        return any_msg(
            b"/cosmos.gov.v1.MsgSubmitProposal",
            msg(1, item)
            + msg(2, coin(10000))
            + msg(3, a)
            + msg(5, b"proposal")
            + msg(6, b"test"),
        )

    warp = any_msg(b"/hyperlane.warp.v1.MsgSetTokenResponse", b"")
    actions = [
        execute(register(b)),
        execute(send(a, b, 30), register(a)),
        execute(warp),
        execute(register(a, b"bad")),
        propose(register(gov)),
        propose(register(a)),
        propose(warp),
        propose(register(gov, b"bad")),
        send(a, b, 1),
    ]
    raw = [tx(0, i, m) for i, m in enumerate(actions)]
    return (
        [[], raw],
        [2, 6, 1, 2, 10, 13, 1, 12, 0],
        lambda h: [q for t in raw for q in queries(t)] if h == 1 else [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)

        # celestia-rs shortens the reason of the failed warp message.
        compare(net, routed, configure, recorded="controller-routed", logs=False)
