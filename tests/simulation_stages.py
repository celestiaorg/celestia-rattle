"""Compare SDK simulation on either side of InitChain, FinalizeBlock and Commit."""

from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_scenario import compare
from simulate_devnets import queries
from test_bank import send


def run(net):
    probes = []

    def scenario(a, b, keys, tx, legacy):
        first = tx(0, 0, send(a, b, 1))
        for raw in (
            b"",
            b"abc",
            msg(1),
            first,
            tx(0, 1, send(a, b, 1)),
            tx(0, 0, send(a, b, 9999999)),
            tx(0, 0, send(a, b, 1), granter=b),
        ):
            for q in queries(raw):
                for h in (0, 1, 2, 3, 2**64 - 1):
                    probes.append(msg(6, next(fields(q))[1] + num(3, h)))
        return [[], [first]], [0], lambda h: []

    records = compare(net, scenario)
    items = probes.copy()
    for q, _, _ in records:
        items.append(q)
        items.extend(probes)
    actual = execute(items, latest_proofs=True)
    expected = oracle(b"".join(map(frame, items)))
    wrong = []
    for i, ((q, r, _), result) in enumerate(zip(expected, actual, strict=True)):
        want = next(fields(r))
        if want != result:
            wrong.append(
                (
                    i // (len(probes) + 1),
                    i % (len(probes) + 1),
                    want[1][:94],
                    result[1][:94],
                )
            )
        if next(fields(q))[0] in (5, 20, 11):
            assert r == records[i // (len(probes) + 1)][1]
    assert not wrong, (len(wrong), wrong[:4])
    print(net, len(items), "simulation and lifecycle replies matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
