"""FinalizeBlock executes inner SDK bytes and meters the outer envelopes."""

from protocol import fields, msg, num
from signed_gas import blobs
from signed_scenario import compare
from test_bank import send
from test_payment import sample


def scenario(a, b, keys, tx, legacy):
    cases = [[]]
    for i, size in enumerate((1, 478, 479, 960, 3000)):
        inner = tx(0, i, blobs(a, size))
        blob = msg(2, dict(fields(sample(size)))[2]) + msg(3, b"BLOB")
        indexed = msg(1, inner) + msg(2, b"\x01") + msg(3, b"INDX")
        wrapped = [
            inner,
            msg(1, inner) + blob,
            indexed,
            msg(1, indexed) + blob,
            msg(1, inner) + num(2, 2) + msg(3, b"INDX"),
        ]
        cases.append([wrapped[i]])
    cases.append([tx(0, 5, send(a, b, 1))])
    return cases, [0] * 6, lambda h: []


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, scenario)
