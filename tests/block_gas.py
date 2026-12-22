"""Finite v9 block meter, compared with v10 phased execution."""

from protocol import fields, msg, num, oracle, frame
from signed_check import execute
from signed_redelegation import history
from signed_scenario import compare
from test_bank import send


def limit(value):
    def configure(raw):
        return b"".join(
            msg(k, num(1, dict(fields(v))[1]) + num(2, value) if k == 1 else v)
            for k, v in fields(raw)
        )

    return configure


def transfers(a, b, keys, tx, legacy):
    def pay(n):
        return tx(0, n, send(a, b, 1), gas=100000)

    # First use publishes the key. Subsequent sends take 67,259 gas.
    block = [pay(i) for i in range(5)] + [b"bad"]
    return (
        [[], block, [pay(4 if legacy else 5)]],
        ([0] * 3 + [11, 11] if legacy else [0] * 5) + [2, 0],
        lambda h: [],
    )


def boundary(a, b, keys, tx, legacy):
    def pay(n):
        return tx(0, n, send(a, b, 1), gas=100000)

    return [[], [pay(i) for i in range(4)], [pay(3)]], [0, 0, 0, 11, 0], lambda h: []


def failures(a, b, keys, tx, legacy):
    def pay(n, amount=1, gas=100000):
        return tx(0, n, send(a, b, amount), gas=gas)

    return (
        [
            [],
            [pay(0), pay(1), pay(2), pay(3, 99999999), pay(4)],
            [pay(3), pay(4), pay(5), pay(9), pay(6)],
            [pay(6), pay(7), pay(8), pay(9, gas=10000), pay(9)],
        ],
        [0, 0, 11, 11, 11] + [0, 0, 0, 11, 11] * 2,
        lambda h: [],
    )


def unlimited(a, b, keys, tx, legacy):
    return [[tx(0, n, send(a, b, 1)) for n in range(7)]], [0] * 7, lambda h: []


def rejected_genesis(net):
    init = next(fields(history(net)[0]))[1]
    request = msg(
        5,
        b"".join(
            msg(k, limit(130000)(v) if k == 3 else v)
            if isinstance(v, bytes)
            else num(k, v)
            for k, v in fields(init)
        ),
    )
    expected = next(fields(oracle(frame(request))[0][1]))
    assert b"exceeds block max gas" in expected[1]
    assert execute([request]) == [expected]


if __name__ == "__main__":
    for net in ["v9-empty", "empty"]:
        rejected_genesis(net)
        compare(net, transfers, consensus=limit(220000))
    compare("v9-empty", boundary, consensus=limit(80511 + 2 * 67259))
    compare("v9-empty", failures, consensus=limit(205000))
    for cap in (0, 2**64 - 1):
        compare("v9-empty", unlimited, consensus=limit(cap))
