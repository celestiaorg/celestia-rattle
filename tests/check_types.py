"""Unknown CheckTx enums and protobuf int32 narrowing at the SDK boundary."""

from protocol import fields, msg, num
from signed_scenario import compare
from test_bank import send
from signed_gas import blobs
from test_payment import sample


def scenario(a, b, keys, tx, legacy):
    good = tx(0, 0, send(a, b, 1))
    pay = tx(0, 0, blobs(a, 1))
    blob = msg(2, dict(fields(sample(1)))[2]) + msg(3, b"BLOB")
    items = [
        b"",
        b"bad",
        msg(1),
        pay,
        good,
        msg(1, pay) + blob,
        msg(1, good) + blob,
        msg(1, b"bad") + blob,
        msg(1, b"bad") + msg(1, b"other") + blob,
        blob,
        blob + num(4, 1),
    ]
    probes = [
        msg(8, msg(1, raw) + num(2, mode))
        for mode in (2, 2**31, 2**64 - 1, 2**32, 2**32 + 1)
        for raw in items
    ]
    return [[], [good]], [0], lambda h: probes if h == 1 else []


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
