"""Packet CheckTx and Recheck across the v9-to-v10 capability reload."""

from protocol import fields, frame, msg, num, oracle
from signed_check import sign, execute
from signed_spend import any_msg
from signed_transfer_errors import configure
from upgrade_check import funded


def run(net):
    init, requests, key, a, _, chain = funded(net, configure)

    def packets(chan, account, seq=0):
        for name in (b"Acknowledgement", b"Timeout", b"RecvPacket"):
            packet = (
                num(1, 11)
                + msg(2, b"transfer")
                + msg(3, chan)
                + msg(4, b"transfer")
                + msg(5, chan)
                + msg(6, b"x")
                + msg(7, num(2, 123))
            )
            ht = num(2, 2)
            if name == b"RecvPacket":
                data = msg(2, b"x") + msg(3, ht) + msg(4, a)
            elif name == b"Acknowledgement":
                data = msg(2, b"x") + msg(3, b"x") + msg(4, ht) + msg(5, a)
            else:
                data = msg(2, b"x") + msg(3, ht) + num(4, 1) + msg(5, a)
            item = any_msg(b"/ibc.core.channel.v1.Msg" + name, msg(1, packet) + data)
            raw = sign(
                key,
                a,
                seq=seq,
                account=account,
                chain=chain,
                messages=[item],
                fee_amount=10000,
            )
            for recheck in [0, 1]:
                yield msg(8, msg(1, raw) + num(2, recheck))

    def expired():
        # After the upgrade Go zero time is cast to unsigned nanoseconds by IBC.
        packet = (
            num(1, 12)
            + msg(2, b"transfer")
            + msg(3, b"channel-8")
            + msg(4, b"transfer")
            + msg(5, b"channel-0")
            + msg(6, b"x")
            + msg(7)
            + num(8, 1)
        )
        item = any_msg(
            b"/ibc.core.channel.v1.MsgRecvPacket",
            msg(1, packet) + msg(2, b"x") + msg(3, num(2, 1)) + msg(4, a),
        )
        raw = sign(
            key, a, seq=1, account=0, chain=chain, messages=[item], fee_amount=10000
        )
        return msg(8, msg(1, raw))

    # Each successful receive recheck reserves one sequence number.
    # BeginBlock repopulates capabilities before Commit replaces the zero header.
    items = [
        init,
        *requests[:29],
        *packets(b"channel-9", 2),
        requests[29],
        *packets(b"channel-0", 0),
        requests[30],
        expired(),
        *packets(b"channel-0", 0, 1),
        requests[31],
        *packets(b"channel-0", 2),
    ]
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, items)))]
    actual = execute(items)
    for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
        if x != y:
            print(i, dict(fields(x[1])), dict(fields(y[1])))
    assert actual == expected
    print(net, len(items), "replies matched")


if __name__ == "__main__":
    run("v9-upgrade")
