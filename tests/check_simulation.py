"""Simulate branches from CheckTx reservations. Commit replaces that state."""

from protocol import msg
from signed_scenario import compare
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    def spend(seq, n):
        return tx(0, seq, send(a, b, n))

    first = spend(0, 1)
    second = spend(1, 2)

    def admit(t):
        return msg(8, msg(1, t))

    def probe(h):
        if h == 1:
            return [
                *queries(first),
                admit(first),
                *queries(first),
                *queries(second),
                *queries(second),
                *queries(spend(1, 980001)),
                admit(second),
                *queries(second),
                *queries(spend(2, 970000)),
            ]
        if h == 2:
            return [*queries(second), *queries(first), admit(first), *queries(second)]
        return [*queries(first), *queries(second)]

    return [[], [], [first]], [0], probe


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
