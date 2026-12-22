"""PFB lane ordering, count and rollback against celestia-rs."""

from proposal_limits import process
from protocol import fields, msg, num
from signed_check import sign
from signed_gas import blobs
from signed_redelegation import history, values
from signed_scenario import compare
from test_bank import send
from test_payment import sample


def run(net):
    requests = history(net)
    chain = dict(fields(next(fields(requests[0]))[1]))[2]
    now = dict(fields(next(fields(requests[3]))[1]))[6]
    header = num(5, 2) + msg(6, now)

    def scenario(a, b, keys, tx, legacy):
        any_msg = blobs(a, 1)
        blob = msg(2, dict(fields(sample(1)))[2]) + msg(3, b"BLOB")
        payments = [
            msg(
                1,
                sign(
                    keys[0],
                    a,
                    seq=i,
                    account=2,
                    chain=chain,
                    gas=200000,
                    fee_amount=1200,
                    messages=[any_msg],
                ),
            )
            + blob
            for i in range(201)
        ]
        normal = tx(1, 0, send(b, a, 1))

        def prepare(items):
            return msg(
                16, num(1, 2000000) + b"".join(msg(2, t) for t in items) + header
            )

        queries = [
            prepare(payments + [normal]),
            process([normal] + payments[:200], header),
            process([normal] + payments, header),
            prepare([payments[0], normal]),
        ]
        return [[], [tx(0, 0, send(a, b, 1))]], [0], lambda h: queries if h == 1 else []

    rows = compare(net, scenario)
    results = [next(fields(reply))[1] for _, reply, _ in rows[3:7]]
    selected = values(results[0], 1)
    assert len(selected) == 201 and not selected[0].endswith(b"BLOB")
    assert [dict(fields(r))[1] for r in results[1:3]] == [1, 2]
    assert values(results[3], 1) == selected[:2]
    print(net, "200 PFBs accepted, 201 rejected")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
