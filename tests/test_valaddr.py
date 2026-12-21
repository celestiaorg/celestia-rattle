"""Provider registration, rollback and historical consensus address queries."""
import json
import unittest

from protocol import fields, msg, num
from test_bank import A, B, block, run, send
from test_bonded import OPERATOR
from test_delegate import batch
from test_downtime import scenario, start
from test_params import compare
from test_slashing import CONS

PREFIX = b"/celestia.valaddr.v1.Query/"


def genesis():
    data = dict(fields(dict(fields(start()))[5]))
    app = json.loads(data[5])
    app["valaddr"] = {"fibre_providers": []}
    return msg(5, msg(1, data[1]) + msg(2, data[2]) + msg(5, json.dumps(app).encode()) + num(6, 1))


def provider(host):
    value = msg(1, OPERATOR.encode()) + msg(2, host)
    return msg(1, b"/celestia.valaddr.v1.MsgSetFibreProviderInfo") + msg(2, value)


class Providers(unittest.TestCase):
    def test_registration(self):
        items = [genesis(), block(1, batch(7, provider(b"example:0"))), msg(11),
                 block(2, batch(7, provider(b"[::1]:7980"))), msg(11),
                 block(3, batch(8, provider(b"example:7981"), send(A, B, 10**15))), msg(11)]
        for h in range(1, 4):
            items.append(msg(6, msg(1, msg(1, CONS)) + msg(2, PREFIX + b"FibreProviderInfo") + num(3, h)))
        values = [dict(fields(v))[7] for k, v in run(items) if k == 7]
        expected = msg(1, msg(1, b"[::1]:7980")) + num(2, 1)
        self.assertEqual(values, [msg(1), expected, expected])


    def test_jailed_grace(self):
        items = scenario(undelegate=False)
        items[0] = genesis()
        items[1] = block(1, batch(7, provider(b"example:7980")))
        # Jail at second 125, with a 15 second validator unbonding period.
        for h, nanos in [(10, 0), (11, 1)]:
            items.extend([msg(20, num(5, h) + msg(6, num(1, 140 + 7 * 86400) + num(2, nanos))), msg(11)])
        for h in [4, 5, 10, 11]:
            items.append(msg(6, msg(1, msg(1, CONS)) + msg(2, PREFIX + b"FibreProviderInfo") + num(3, h)))
            items.append(msg(6, msg(2, PREFIX + b"AllBondedFibreProviders") + num(3, h)))
        values = [dict(fields(v)).get(7, b"") for k, v in run(items) if k == 7]
        self.assertEqual([2 in dict(fields(v)) for v in values[::2]], [True, True, True, False])
        self.assertEqual([bool(v) for v in values[1::2]], [True, False, False, False])


if __name__ == "__main__":
    cons = b"celestiavalcons1xlyesjy5279j6emq676funp5cejheh3pd8hzpe"
    compare([(PREFIX + b"FibreProviderInfo", msg(1, cons)),
             (PREFIX + b"AllBondedFibreProviders", b"")], "fibre", (1, 9, 11, 150))
    print("Matched eight historical Fibre provider queries")
