"""Compare full ExecTxResult bytes and commit after mixed ante failures."""

from proposal_ante import transactions
from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history, values


def run(net, rows, others=(), text=b""):
    """Compare all results. Those named in others have the text of Go instead."""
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
        if name in others:
            a, b = ([f for f in fields(r) if f[0] != 3] for r in (x, y))
            if a == b and text in values(y, 3)[0]:
                continue
        if x != y:
            errors.append((name, values(x, 9), values(y, 9)))
    print(net, len(items), len(errors))
    assert not errors, errors[:6]
    if not others:
        assert actual == expected
        return
    # Failed transactions leave no trace in the state.
    rest = [[f for f in fields(r[3][1]) if f[0] != 2] for r in (expected, actual)]
    assert rest[0] == rest[1]
    assert actual[:3] + actual[4:] == expected[:3] + expected[4:]


if __name__ == "__main__":
    items = transactions()
    for net in ("empty", "v9-empty"):
        run(net, items.items())
