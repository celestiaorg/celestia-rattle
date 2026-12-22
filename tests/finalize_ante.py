"""Compare full ExecTxResult bytes and commit after mixed ante failures."""

from proposal_ante import transactions
from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history, values


def run(net, rows):
    items, names = zip(*rows)
    start = history(net)
    body = next(fields(start[3]))[1]
    block = msg(20, b"".join(msg(1, x) for x in items) + body)
    requests = start[:3] + [block, *start[4:7]]
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))]
    actual = execute(requests)
    errors = []
    for name, x, y in zip(
        names, values(expected[3][1], 2), values(actual[3][1], 2), strict=True
    ):
        if x != y:
            errors.append((name, values(x, 9), values(y, 9)))
    print(net, len(items), len(errors))
    assert not errors, errors[:6]
    assert actual == expected


if __name__ == "__main__":
    items = transactions()
    for net in ("empty", "v9-empty"):
        run(net, items.items())
