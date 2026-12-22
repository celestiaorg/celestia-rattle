"""Compare relay admission and simulation on the local IBC connection."""

from localhost_packets import configure, handshake, payments
from protocol import fields, msg, num
from simulate_devnets import queries
from signed_scenario import compare


def scenario(a, b, keys, tx, legacy):
    send, recv, ack, _ = payments(a, b)
    _, bad_recv, bad_ack, _ = payments(a, b, proof=b"wrong")
    items = handshake(a) + [send, recv, ack]

    def probe(h):
        def check(seq, it, again=False):
            raw = tx(0, seq, it)
            return [*queries(raw), msg(8, msg(1, raw) + num(2, int(again)))]

        if h == 5:
            return check(4, recv) + check(4, send) + check(5, recv)
        if h == 6:
            return check(5, bad_recv) + check(5, recv) + check(6, recv) + check(6, ack)
        if h == 7:
            return (
                check(6, recv, True) + check(6, bad_ack) + check(6, ack) + check(7, ack)
            )
        if h == 8:
            return check(7, ack) + check(7, recv)
        return []

    return (
        [[], *[[tx(0, i, it)] for i, it in enumerate(items)]],
        [0] * len(items),
        probe,
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario, configure)
        codes = [
            dict(fields(next(fields(r))[1])).get(1, 0)
            for q, r, _ in records
            if next(fields(q))[0] == 8
        ]
        assert codes == [30, 0, 30, 2, 0, 22, 30, 22, 2, 0, 22, 22, 30], codes
        print(net, len(codes), "relay checks and", 2 * len(codes), "simulation queries")
