"""Versioned SDK and nested message counts in PrepareProposal and ProcessProposal."""

from math import isqrt

from protocol import fields, frame, msg, num
from signed_check import sign
from signed_redelegation import history, values
from signed_scenario import compare
from signed_spend import any_msg
from test import cli
from test_bank import send


def process(txs, header):
    square = cli("construct", 128, 64, data=b"".join(map(frame, txs)))
    return msg(
        17,
        b"".join(msg(1, t) for t in txs)
        + header
        + num(9, isqrt(len(square) // 512))
        + msg(10, cli("hash", data=square)),
    )


def run(net):
    reqs = history(net)
    chain = dict(fields(next(fields(reqs[0]))[1]))[2]
    now = dict(fields(next(fields(reqs[3]))[1]))[6]
    expected = []

    def scenario(a, b, keys, tx, legacy):
        def batch(seq, count, nested=False):
            m = send(a, b, 1)
            messages = [m] * count
            if nested:
                messages = [
                    any_msg(
                        b"/cosmos.authz.v1beta1.MsgExec", msg(1, a) + msg(2, m) * count
                    )
                ]
            return sign(
                keys[0],
                a,
                seq=seq,
                chain=chain,
                account=2,
                messages=messages,
                gas=5000000,
                fee_amount=50000,
            )

        header = num(5, 2) + msg(6, now)
        queries = []
        for nested in (False, True):
            base = batch(0, 598 if nested else 300)
            for n in (300, 301):
                txs = [base, batch(1, n - 299 if nested else n, nested)]
                keep = n == 300 or nested and legacy
                candidates = txs if keep else txs[:1]
                queries.append(
                    msg(16, num(1, 2000000) + b"".join(msg(2, t) for t in txs) + header)
                )
                queries.append(process(txs, header))
                expected.append((len(candidates), 1 if keep else 2))
        return [[], [tx(0, 0, send(a, b, 1))]], [0], lambda h: queries if h == 1 else []

    rows = compare(net, scenario)
    actual = [
        (len(values(next(fields(r))[1], 1)), dict(fields(next(fields(s))[1]))[1])
        for (_, r, _), (_, s, _) in zip(rows[3:-2:2], rows[4:-2:2], strict=True)
    ]
    assert actual == expected, (actual, expected)
    print(net, actual)


if __name__ == "__main__":
    for net in ["empty", "v9-empty"]:
        run(net)
