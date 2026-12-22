"""TransferAuthorization allocations, allowlists, memo restrictions and exhaustion."""

from protocol import msg, num
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg, coin
from import_grants import AUTH

TRANSFER = b"/ibc.applications.transfer.v1.MsgTransfer"
TYPE = b"/ibc.applications.transfer.v1.TransferAuthorization"
MAX = 2**256 - 1


def configure(g, a, b):
    setup(g, a, b, bytes(range(32)), 1750000000000000000)
    g["authz"]["authorization"] = [
        dict(
            granter=a.decode(),
            grantee=b.decode(),
            authorization={
                "@type": TYPE.decode(),
                "allocations": [
                    dict(
                        source_port="transfer",
                        source_channel="channel-0",
                        spend_limit=[dict(denom="utia", amount="11")],
                        allow_list=["ok"],
                        allowed_packet_data=[],
                    )
                ],
            },
        )
    ]


def alloc(i, limit, receivers=(), memos=()):
    return msg(
        1,
        msg(1, b"transfer")
        + msg(2, f"channel-{i}".encode())
        + (msg(3, coin(limit)) if limit else b"")
        + b"".join(msg(4, v) for v in receivers)
        + b"".join(msg(5, v) for v in memos),
    )


def scenario(a, b, keys, tx, legacy):
    def grant(*items):
        return any_msg(
            AUTH + b"MsgGrant",
            msg(1, a) + msg(2, b) + msg(3, msg(1, any_msg(TYPE, b"".join(items)))),
        )

    def send(amt, receiver=b"ok", memo=b"", chan=0):
        return any_msg(
            TRANSFER,
            msg(1, b"transfer")
            + msg(2, f"channel-{chan}".encode())
            + msg(3, coin(amt))
            + msg(4, a)
            + msg(5, receiver)
            + msg(6)
            + num(7, 1900000000000000000)
            + (msg(8, memo) if memo else b""),
        )

    def do(i, *items):
        return tx(
            1,
            i,
            any_msg(AUTH + b"MsgExec", msg(1, b) + b"".join(msg(2, v) for v in items)),
        )

    bad = [
        grant(),
        grant(alloc(0, 1), alloc(0, 1)),
        grant(alloc(1, None)),
        grant(alloc(1, 10, [b"ok", b"ok"])),
        grant(msg(1, msg(1, b"x") + msg(2, b"channel-1") + msg(3, coin(3)))),
        grant(msg(1, msg(1, b"transfer") + msg(2, b"channel-1") + msg(3, coin(0)))),
    ]
    cases = [
        [tx(0, i, m) for i, m in enumerate(bad)],
        [do(0, send(1, memo=b"no")), do(1, send(11))],
        [
            tx(
                0,
                len(bad),
                grant(
                    alloc(0, 20, [b"first", b"ok"], [b"left", b" right "]), alloc(1, 40)
                ),
            )
        ],
        [
            do(2, send(1, b"denied")),
            do(3, send(1, memo=b"none")),
            do(4, send(1, chan=8)),
            do(5, send(21, memo=b"left")),
        ],
        [do(6, send(5, memo=b"right"), send(100, memo=b"left"))],
        [do(7, send(5, memo=b"right"))],
        [do(8, send(15, memo=b"left"))],
        [do(9, send(1)), do(10, send(40, chan=1))],
        [tx(0, len(bad) + 1, grant(alloc(0, MAX, memos=[b"*"])))],
        [do(11, send(5000, memo=b"any"))],
    ]
    query = msg(
        6,
        msg(1, msg(1, a) + msg(2, b) + msg(3, TRANSFER))
        + msg(2, AUTH + b"Query/Grants"),
    )
    return (
        cases,
        [10, 4, 6, 10, 2, 6, 10, 0, 0, 5, 10, 16, 3, 3, 0, 0, 16, 0, 0, 0],
        lambda h: [query],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario, configure)
