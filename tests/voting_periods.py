"""Voting periods whose order depends on how Go turns them into floats."""

from gov_params import params
from protocol import msg, num
from signed_spend import any_msg
from voted import GOV, run

PAIRS = [
    (9693789492988938, 9693789492988939),
    (9061535491931375, 9061535491931377),
    (2**63 - 2, 2**63 - 1),
]


def build(a, b, validator, version):
    out = []
    for periods in PAIRS:
        expedited, voting = [num(1, n // 10**9) + num(2, n % 10**9) for n in periods]
        p = params(3, voting).replace(msg(10, num(1, 3)), msg(10, expedited))
        update = msg(1, GOV) + msg(2, p)
        out.append([any_msg(b"/cosmos.gov.v1.MsgUpdateParams", update)])
    return out


if __name__ == "__main__":
    run("voting-periods", build)
