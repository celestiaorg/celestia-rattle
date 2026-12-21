"""Fibre BeginBlock advances the freshness floor monotonically."""
import json
import unittest
from protocol import fields, msg, num
from test_bank import genesis, run
from test_params import compare


def init():
    data = dict(fields(dict(fields(genesis()))[5]))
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


if __name__ == "__main__":
    routes = [(b"/celestia.fibre.v1.Query/Params", b""), (b"/store/fibre/key", b"\x07")]
    compare(routes)
    compare(routes, "fibre", (1, 45, 90, 150))
    print("Matched 16 Fibre parameter and floor responses")
