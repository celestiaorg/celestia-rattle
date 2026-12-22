"""Exercise packet queries on every historical ICS-20 channel state."""

from historical import compare_history
from protocol import fields, msg, num
from signed_redelegation import history

CHANNEL = b"/ibc.core.channel.v1.Query/"
CONNECTION = b"/ibc.core.connection.v1.Query/Connection"


def queries():
    for name in (b"connection-0", b"connection-9", b"bad"):
        yield CONNECTION, msg(1, name)
    for port, channel in (
        (b"transfer", b"channel-0"),
        (b"transfer", b"channel-1"),
        (b"", b""),
        (b"transfer", b"chan/0"),
    ):
        key = msg(1, port) + msg(2, channel)
        for method in (
            b"Channel",
            b"NextSequenceSend",
            b"NextSequenceReceive",
            b"Upgrade",
            b"UpgradeError",
        ):
            yield CHANNEL + method, key
        for seq in (0, 1, 2, 7):
            for method in (
                b"PacketCommitment",
                b"PacketReceipt",
                b"PacketAcknowledgement",
            ):
                yield CHANNEL + method, key + num(3, seq)


def check(net):
    methods = list(queries())
    upgrade = net == "ibc-upgrades"
    if upgrade:
        methods = [
            (CHANNEL + method, msg(1, b"icahost") + msg(2, f"channel-{c}".encode()))
            for c in range(4)
            for method in (
                b"Channel",
                b"NextSequenceReceive",
                b"NextSequenceSend",
                b"Upgrade",
                b"UpgradeError",
            )
        ]
    replies = compare_history(history(net), lambda h: methods, ibc_fixture=upgrade)
    seen = set()
    for i, r in enumerate(replies):
        body = dict(fields(next(fields(r))[1]))
        if 7 in body:
            seen.add(methods[i % len(methods)][0].split(b"/")[-1])
    print(net, len(replies), "packet queries matched", sorted(seen))
    if upgrade:
        assert {b"Upgrade", b"UpgradeError"} <= seen
    else:
        assert {b"PacketAcknowledgement", b"PacketCommitment", b"PacketReceipt"} <= seen


if __name__ == "__main__":
    for n in ("ibc", "v9-ibc", "ibc-upgrades"):
        check(n)
