"""Drive CAT using recorded New checks. The pool schedules its own rechecks."""

import sys

from mempool import first, reap, test
from protocol import fields, oracle
from signed_replay import ROOT, values
from standalone import NETWORKS


def replay(net):
    records = oracle((ROOT / net / "abci.rec").read_bytes(), True)
    ops = []
    pending = []
    for req, reply, _ in records:
        tag, b = next(fields(req))
        if tag == 8:
            m = dict(fields(b))
            if not m.get(2):
                tx = m.get(1, b"")
                ops.extend([bytes([1]) + tx, bytes([5]) + tx, first(2)])
        if tag in (5, 20, 11) and next(fields(reply))[0] != 1:
            if tag == 20:
                pending = values(b, 1)
                ops.extend([reap(), reap(2048, 500000), bytes([7])])
            ops.append(bytes([0]) + req)
            if tag == 11:
                ops.extend([bytes([7]), first(-1)])
                ops.extend(bytes([5]) + t for t in pending)
    print(net, flush=True)
    test(ops)


if __name__ == "__main__":
    for name in sys.argv[1:] or NETWORKS:
        replay(name)
