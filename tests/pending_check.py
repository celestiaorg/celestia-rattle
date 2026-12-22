"""Interleave CheckTx, sequence and simulation requests between finalize and commit."""

import hashlib
from protocol import msg, num, fields
from proposal_limits import process
from signed_redelegation import history
from signed_check import public, sign
from signed_scenario import compare
from simulate_devnets import queries
from test_bank import send


def run(net, reserve):
    pending = {}
    records = history(net)
    now = dict(fields(next(fields(records[5]))[1]))[6]
    chain = dict(fields(next(fields(records[0]))[1]))[2]

    def scenario(a, b, keys, tx, legacy):
        signer = hashlib.new(
            "ripemd160", hashlib.sha256(public(keys[0])).digest()
        ).digest()
        seq = msg(21, msg(1, signer))

        def pay(n):
            return tx(0, n, send(a, b, 1))

        def check(n):
            return msg(8, msg(1, pay(n)))

        def probe(h):
            if h == 1 and reserve:
                return [seq, check(0), seq, check(1), seq]
            return [seq, msg(3)]

        header = num(5, 3) + msg(6, now)
        proposals = [
            msg(16, num(1, 2000000) + msg(2, pay(0)) + msg(2, pay(1)) + header),
            process([pay(0)], header),
            process([pay(1)], header),
        ]
        zero = sign(
            keys[0],
            a,
            seq=0,
            account=0,
            chain=chain,
            messages=[send(a, b, 1)],
            gas=300000,
            fee_amount=10000,
        )
        pending[0] = [seq, check(0), seq, msg(8, msg(1, zero)), seq]
        pending[1] = [seq, msg(3), check(0), seq, msg(8, msg(1, zero)), seq]
        pending[2] = [
            seq,
            msg(3),
            check(0),
            seq,
            check(1),
            seq,
            check(2),
            seq,
            *queries(pay(3)),
            *proposals,
            msg(8, msg(1, pay(3)) + num(2, 1)),
            seq,
        ]
        pending[3] = [seq, msg(3), check(2), seq, *queries(pay(3)), seq]
        return [[], [pay(0)], [pay(1)]], [0, 0], probe

    compare(net, scenario, before_commit=pending.get, after_init=lambda: pending[0])


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for reserve in (False, True):
            run(net, reserve)
