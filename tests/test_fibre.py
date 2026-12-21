"""Fibre BeginBlock advances the freshness floor monotonically."""
import json
import unittest
from protocol import fields, msg, num
from test_bank import A, balance, block, query, run
from test_auth import initial
from test_delegate import batch
from test_params import compare


def init():
    data = dict(fields(dict(fields(initial()))[5]))
    app = json.loads(data[5])
    app["fibre"] = {"params": {
        "withdrawal_delay": "86400s", "payment_promise_timeout": "3600s",
        "payment_promise_height_window": "1000", "shard_retention": "14400s",
        "full_stake_storage_budget": "2199023255552",
    }}
    return msg(5, msg(1, data[1]) + msg(2, data[2]) + msg(5, json.dumps(app).encode()) + num(6, 1))


class Fibre(unittest.TestCase):
    def test_history(self):
        items = [init()]
        for h, seconds in enumerate([0, 86401, 86401, 951868800], 1):
            body = num(5, h) + msg(6, num(1, seconds) + num(2, 123))
            items.extend([msg(20, body), msg(11)])
        for h in range(1, 5):
            items.append(msg(6, msg(1, b"\x07") + msg(2, b"/store/fibre/key") + num(3, h)))
        self.assertEqual([dict(fields(v))[7] for k, v in run(items) if k == 7], [
            b"1969-12-31T00:00:00.000000123",
            b"1970-01-01T00:00:01.000000123",
            b"1970-01-01T00:00:01.000000123",
            b"2000-02-29T00:00:00.000000123",
        ])


    def test_withdrawals(self):
        def escrow(kind, n):
            coin = msg(1, b"utia") + msg(2, str(n).encode())
            return msg(1, b"/celestia.fibre.v1.Msg" + kind) + msg(2, msg(1, A) + msg(2, coin))

        def pending(h):
            return msg(6, msg(1, msg(1, A)) + msg(2, b"/celestia.fibre.v1.Query/Withdrawals") + num(3, h))

        deposit = escrow(b"DepositToEscrow", 1000)
        withdraw = escrow(b"RequestWithdrawal", 300)
        fail = batch(7, deposit, withdraw, withdraw)
        items = [init(), block(1, fail), msg(11), block(2, batch(8, deposit, withdraw)), msg(11)]
        for h, seconds in enumerate([86509, 86510, 86511], 3):
            items.extend([msg(20, num(5, h) + msg(6, num(1, seconds))), msg(11)])
        replies = run(items + [query(A, h) for h in range(1, 6)] + [pending(h) for h in range(1, 6)])
        values = [v for k, v in replies if k == 7]
        self.assertEqual([10**12 - balance(v) for v in values[:5]], [3, 1006, 1006, 706, 706])
        self.assertEqual([7 in dict(fields(v)) for v in values[5:]], [False, True, True, False, False])


if __name__ == "__main__":
    routes = [(b"/celestia.fibre.v1.Query/Params", b""), (b"/store/fibre/key", b"\x07")]
    compare(routes)
    signer = b"celestia1a6e55cx7pjk75d8s6gawcax3snzt2ry3jqcr9h"
    routes += [(b"/celestia.fibre.v1.Query/" + name, msg(1, signer)) for name in
               (b"EscrowAccount", b"Withdrawals", b"IsPaymentProcessed")]
    compare(routes, "fibre", (1, 13, 21, 45, 90, 150))
    print("Matched 38 historical Fibre responses")
