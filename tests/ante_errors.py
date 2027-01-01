"""Compare malformed transactions through both CheckTx and FinalizeBlock."""

from protocol import msg, num
from signed_scenario import compare
from test_bank import A, B, send


def transactions():
    body = msg(1, send(A, B, 5))
    yield from [
        b"",
        b"\0",
        b"\x0a",
        msg(1),
        msg(4),
        msg(2) + msg(1),
        msg(1, b"\xff"),
        msg(1, msg(7)),
        msg(1, msg(1, msg(1, b"/bad"))),
        msg(2, msg(9)),
        msg(1) + msg(1),
        msg(1, body),
    ]

    def tx(gas=200000, fee=b"800", extra=b"", n=1):
        coin = msg(1, msg(1, b"utia") + msg(2, fee))
        auth = msg(2, msg(2, coin + num(2, gas)))
        return msg(1, body + extra) + auth + msg(3, b"s" * 64) * n

    yield from [
        tx(n=0),
        tx(n=2),
        tx(fee=b"-1"),
        tx(fee=b""),
        tx(gas=2**63),
        tx(extra=msg(2, b"x" * 257)),
        tx(extra=num(3, 1)),
        tx(gas=0),
        tx(gas=999),
        tx(gas=1000),
        tx(gas=1500),
    ]


CODES = [2, 2, 18, *[2] * 6, 18, 111222, 15, 4, 13, 13, 18, 12, 30, *[11] * 4]


def scenario(_a, _b, _keys, _tx, v9):
    txs = list(transactions())

    def queries(height):
        return [msg(8, msg(1, tx)) for tx in txs] if height == 1 else []

    return [[], txs], [18 if v9 else 2, *CODES], queries


if __name__ == "__main__":
    for network in ("empty", "v9-empty"):
        compare(network, scenario)
