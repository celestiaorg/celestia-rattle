"""Exercise invalid fee payers and granters before and during delivery."""

from protocol import fields, msg, num
from signed_scenario import compare
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    good = tx(0, 0, send(a, b, 1))
    raw = dict(fields(good))
    auth = dict(fields(raw[2]))
    invalid = [
        b"bad",
        b" " * 10,
        b"0123456789",
        a[:5].upper() + a[5:],
        a[:-1] + b"!",
        a[:-2],
        a[:-1] + (b"a" if a[-1:] != b"a" else b"b"),
        b"cosmos" + a[8:],
        b"\xff",
        b"x" * 1024,
    ]
    probes = []
    deliveries = []
    for tag in (3, 4):
        for value in invalid:
            info = msg(1, auth[1]) + msg(2, auth[2] + msg(tag, value))
            bad = msg(1, raw[1]) + msg(2, info) + msg(3, raw[3])
            probes.extend(
                [msg(8, msg(1, bad)), msg(8, msg(1, bad) + num(2, 1)), *queries(bad)]
            )
            deliveries.append(bad)
    return (
        [[], deliveries + [good]],
        [7] * len(invalid) + [111222] * len(invalid) + [0],
        lambda h: probes if h == 1 else [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
