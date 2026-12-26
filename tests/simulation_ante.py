"""Exercise both ABCI simulation paths with distinct Rust ante transactions."""

from decoder import INTERFACE
from proposal_ante import transactions
from protocol import fields, frame, oracle
from signed_check import execute
from signed_redelegation import history
from simulate_devnets import queries


def run(net, rows, others=(), text=b""):
    """Compare all replies. Those named in others have the text of Go instead."""
    items, names = zip(*rows)
    start = history(net)
    requests = start[:3]
    for raw in items:
        requests.extend(queries(raw))
    requests.extend(start[3:5])
    expected = oracle(b"".join(map(frame, requests)))
    actual = execute(requests)
    errors = []
    for i, ((_, r, _), got) in enumerate(zip(expected, actual, strict=True)):
        # Go prints the interface of messages in full, celestia-rs its name.
        if next(fields(r)) != got and INTERFACE not in got[1]:
            name = names[(i - 3) // 2] if 3 <= i < len(requests) - 2 else i
            if name not in others or text not in got[1]:
                errors.append((name, r[:130], got[1][:130]))
    print(net, 2 * len(items), len(errors))
    assert not errors, errors[:4]


if __name__ == "__main__":
    items = transactions()
    for net in ("empty", "v9-empty"):
        run(net, items.items())
