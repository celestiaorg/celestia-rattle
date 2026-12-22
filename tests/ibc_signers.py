"""Compare relayer signer checks at different stages of IBC ValidateBasic."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send
from test_bonded import OPERATOR


def scenario(a, b, keys, tx, legacy):
    port = msg(1, b"transfer")
    ids = port + msg(2, b"channel-5")
    remote = msg(2, b"channel-1")
    conn = msg(1, b"connection-0")
    client = msg(1, b"07-tendermint-0")
    ver = msg(1, b"1") + msg(2, b"ORDER_ORDERED")

    def p(i):
        return msg(i, b"proof")

    cases = [
        ("RecvPacket", 4, p(2)),
        ("Timeout", 5, p(2) + num(4, 1)),
        ("TimeoutOnClose", 6, p(2) + p(3) + num(5, 1)),
        ("Acknowledgement", 5, p(2) + p(3)),
        ("PruneAcknowledgements", 4, ids),
        ("ChannelCloseInit", 3, ids),
        ("ChannelCloseConfirm", 5, ids + p(3)),
        ("ChannelOpenConfirm", 5, ids + p(3)),
        ("ChannelOpenAck", 7, ids + msg(3, b"channel-0") + p(5)),
        ("ChannelOpenInit", 3, port + msg(2, num(1, 1))),
        ("ChannelOpenTry", 7, port + msg(3, num(1, 2) + msg(3, remote)) + p(5)),
        ("ChannelUpgradeCancel", 6, ids),
        ("ChannelUpgradeOpen", 7, ids + num(3, 3) + num(4, 1) + p(5)),
        ("ChannelUpgradeAck", 7, ids + p(4) + p(5)),
        ("ChannelUpgradeConfirm", 8, ids + num(3, 5) + p(5) + p(6)),
        ("ChannelUpgradeTimeout", 6, ids + msg(3, num(1, 3)) + p(4)),
        (
            "ChannelUpgradeTry",
            9,
            ids
            + msg(3, b"connection-2")
            + msg(4, num(1, 2) + msg(2, b"connection-0") + msg(3, b"v1"))
            + num(5, 1)
            + p(6)
            + p(7),
        ),
        ("ConnectionOpenInit", 5, client),
        ("ConnectionOpenConfirm", 4, conn + p(2)),
        ("ConnectionOpenAck", 10, conn + msg(2, b"connection-1") + msg(3, ver) + p(6)),
        (
            "ConnectionOpenTry",
            12,
            client + msg(4, msg(2, b"connection-1")) + msg(6, ver) + p(8),
        ),
    ]
    raw = []
    for name, field, body in cases:
        mod = b"connection" if name.startswith("Connection") else b"channel"
        url = b"/ibc.core." + mod + b".v1.Msg" + name.encode()
        for who in [b"bad", OPERATOR.encode()]:
            raw.append(tx(0, 0, any_msg(url, body + msg(field, who))))

    def probe(h):
        return (
            [q for t in raw for q in [*queries(t), msg(8, msg(1, t))]] if h == 1 else []
        )

    return [[], raw + [tx(0, 0, send(a, b, 1))]], [5] * len(raw) + [0], probe


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
