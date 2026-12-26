"""Proposal admission of SDK wire vectors and signed index envelopes."""

from finalize_decoder import vectors
from proposal_ante import run
from proposal_limits import process
from protocol import fields, msg, num
from signed_scenario import compare
from signed_gas import blobs
from test_bank import send
from test_payment import sample


def scenario(a, b, keys, tx, legacy):
    pay = tx(0, 0, blobs(a, 479))
    good = tx(0, 0, send(a, b, 1))
    blob = msg(2, dict(fields(sample(479)))[2]) + msg(3, b"BLOB")

    def index(inner):
        return msg(1, inner) + msg(2, b"\x01") + msg(3, b"INDX")

    def prepare(*xs):
        return msg(16, num(1, 10000000) + b"".join(msg(2, x) for x in xs) + num(5, 2))

    items = [
        pay,
        index(pay),
        msg(1, pay) + blob,
        msg(1, index(pay)) + blob,
        index(good),
        msg(1, good) + blob,
    ]
    qs = [prepare(*row) for x in items for row in [[x], [x, good], [good, x]]]
    qs.extend(process([x], num(5, 2)) for x in items)
    return [[], [good]], [0], lambda h: qs if h == 1 else []


if __name__ == "__main__":
    rows = vectors()
    for net in ("empty", "v9-empty"):
        # celestia-rs proposes a payment without blobs, which Go v10 drops.
        compare(net, scenario, recorded="proposal-decoder")
    compare("empty", scenario, recorded="proposal-decoder", version=11)
    for net in ("empty", "v9-empty"):
        run(net, rows)
