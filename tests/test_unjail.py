"""Check the precise jail deadline before and after validator queue maturity."""
import json
import subprocess
import unittest

from protocol import fields, frame, HERE, msg, num
from test_bank import balance, block, query, run
from test_bonded import OPERATOR, POOL
from test_delegate import batch
from test_downtime import ADDR, scenario
from test_unbond import WAITING


def requests(delay):
    initial, *rest = scenario(undelegate=False)
    data = dict(fields(dict(fields(initial))[5]))
    app = json.loads(data[5])
    app["slashing"]["params"]["downtime_jail_duration"] = f"{delay}s"
    items = [msg(5, msg(1, data[1]) + msg(2, data[2]) + msg(5, json.dumps(app).encode()) + num(6, 1))]
    # Keep the same votes but omit the original undelegation.
    items.extend(rest[:10])
    unjail = msg(1, b"/cosmos.slashing.v1beta1.MsgUnjail") + msg(2, msg(1, OPERATOR.encode()))
    deadline = 5 + delay // 5
    for height in range(6, deadline + 4):
        txs = [batch(8 + height - deadline, unjail)] if deadline - 1 <= height <= deadline + 1 else []
        items.extend([block(height, *txs), msg(11)])
    # Miss another vote after rebonding and wait for the new queue entry.
    for height in range(deadline + 4, deadline + 9):
        body = dict(fields(block(height)))[20]
        if height <= deadline + 5:
            vote = msg(1, msg(1, ADDR) + num(3, 4)) + num(3, 1)
            body += msg(2, msg(2, vote))
        items.extend([msg(20, body), msg(11)])
    return items


class Unjail(unittest.TestCase):
    def test_deadline(self):
        for delay in [10, 60]:
            items = requests(delay)
            replies = run(items + [query(POOL.encode(), 8 + delay // 5), query(WAITING, 8 + delay // 5), query(WAITING)])
            results = [dict(fields(tx)).get(1, 0) for k, v in replies if k == 21
                       for tag, tx in fields(v) if tag == 2]
            self.assertEqual([bool(code) for code in results], [True, False, True])
            self.assertEqual([balance(v) for k, v in replies if k == 7], [4500000, 0, 4100000])


if __name__ == "__main__":
    for delay in [10, 60]:
        items = requests(delay)
        rust = subprocess.check_output([HERE.parent / "target/bank_oracle"],
                                       input=b"".join(map(frame, items)))
        actual = [dict(fields(v))[5] for k, v in run(items) if k == 21]
        assert len(actual) == 13 + delay // 5
        assert len(rust) == 32 * len(actual)
        for i, root in enumerate(actual):
            assert root == rust[i*32:i*32+32], (delay, i+1)
        print("Matched", len(actual), "commitments with jail duration", delay, "seconds")
