"""CheckTx replay protection on ordered and unordered IBC channels."""

from import_channels import configure
from protocol import msg, num, fields
from signed_scenario import compare
from signed_spend import any_msg


def scenario(a, b, keys, tx, legacy):
    def recv(i, n):
        p = (
            num(1, n)
            + msg(2, b"transfer")
            + msg(3, f"channel-{i + 8}".encode())
            + msg(4, b"transfer")
            + msg(5, f"channel-{i}".encode())
            + msg(6, b"x")
            + msg(7, num(2, 100))
        )
        return any_msg(
            b"/ibc.core.channel.v1.MsgRecvPacket",
            msg(1, p) + msg(2, b"x") + msg(3, num(2, 1)) + msg(4, a),
        )

    def checks(h):
        def check(seq, *items):
            return msg(8, msg(1, tx(0, seq, *items)) + num(2, 1))

        if h == 2:
            return [check(0, recv(1, 5), recv(0, 7))]
        return [
            check(0, recv(0, 2), recv(1, 4)),
            check(0, recv(1, 5), recv(1, 7)),
            check(0, recv(1, 5), recv(0, 2)),
            check(1, recv(1, 5)),
            check(1, recv(0, 7), recv(0, 7)),
            check(2, recv(0, 7), recv(1, 5)),
            check(2, recv(1, 6)),
        ]

    return [[], []], [], checks


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario, configure)
        codes = [
            dict(fields(next(fields(r))[1])).get(1, 0)
            for q, r, _ in records
            if next(fields(q))[0] == 8
        ]
        assert codes == [22, 21, 0, 22, 0, 22, 0, 0], codes
