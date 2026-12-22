"""A full square must not reserve the discarded payment's sequence or fees."""

from proposal_limits import process
from protocol import fields, msg, num
from signed_check import sign
from signed_gas import blobs
from signed_redelegation import history, values
from signed_scenario import compare
from test_payment import sample


def run(net):
    req = history(net)
    chain = dict(fields(next(fields(req[0]))[1]))[2]
    timestamp = dict(fields(next(fields(req[3]))[1]))[6]
    header = num(5, 2) + msg(6, timestamp)
    expected = []

    def configure(g, a, b):
        g["blob"]["params"]["gov_max_square_size"] = "2"

    def scenario(a, b, keys, tx, legacy):
        def payment(n, seq):
            sdk = sign(
                keys[0],
                a,
                seq=seq,
                account=2,
                chain=chain,
                gas=300000,
                fee_amount=10000,
                messages=[blobs(a, n)],
            )
            return msg(1, sdk) + msg(2, dict(fields(sample(n)))[2]) + msg(3, b"BLOB")

        big = payment(3000, 0)
        small = payment(1, 0)
        other = payment(1, 1)

        def prepare(*items):
            return msg(16, num(1, 50000) + b"".join(msg(2, t) for t in items) + header)

        expected.extend([small, other])
        requests = [
            prepare(big, small, other),
            process([big], header),
            process([small, other], header),
            prepare(small, other),
        ]
        return [[], []], [], lambda h: requests if h == 1 else []

    records = compare(net, scenario, configure)
    replies = [next(fields(a))[1] for _, a, _ in records[3:7]]
    assert replies[0] == replies[3] and values(replies[0], 1) == expected
    assert [dict(fields(x))[1] for x in replies[1:3]] == [2, 1]
    print(net, "square limit and rollback")


if __name__ == "__main__":
    for net in ["empty", "v9-empty"]:
        run(net)
