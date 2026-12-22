"""Compare IBC cursors and packet gaps on both ordered and unordered channels."""

from historical import compare_history
from protocol import msg, num
from signed_redelegation import history
from client_queries import CHAN, CONN


def methods(port, channels):
    pages = (b"", num(3, 1), num(2, 1) + num(3, 1) + num(4, 1), num(3, 1) + num(5, 1))
    for page in pages:
        yield CONN + b"Connections", msg(1, page)
        yield CHAN + b"Channels", msg(1, page)
        yield CHAN + b"ConnectionChannels", msg(1, b"connection-0") + msg(2, page)
    yield CONN + b"Connections", msg(1, msg(1, b"/connection-localhost") + num(3, 1))
    yield (
        CHAN + b"Channels",
        msg(1, msg(1, b"/ports/" + port + b"/channels/channel-0") + num(3, 1)),
    )
    for i in channels:
        key = msg(1, port) + msg(2, f"channel-{i}".encode())
        for page in pages:
            for p in (b"PacketCommitments", b"PacketAcknowledgements"):
                yield CHAN + p, key + msg(3, page)
        yield CHAN + b"PacketAcknowledgements", key + msg(4, bytes([1, 2, 1, 7]))
        for p in (b"UnreceivedPackets", b"UnreceivedAcks"):
            for sequence in ([1, 2, 3, 7, 1], [1, 0, 2], []):
                yield CHAN + p, key + msg(3, bytes(sequence))


def check(net):
    expanded = net == "ibc-upgrades"
    probes = list(
        methods(
            b"icahost" if expanded else b"transfer",
            (0, 1, 2, 9) if expanded else (0, 9),
        )
    )
    replies = compare_history(history(net), lambda h: probes, ibc_fixture=expanded)
    print(net, len(replies), "IBC list and packet gap queries matched")


if __name__ == "__main__":
    for net in ("ibc", "v9-ibc", "ibc-upgrades"):
        check(net)
