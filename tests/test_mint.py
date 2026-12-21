import unittest
from test import fixture, cli


def scaled(d):
    return int(d.replace(".", ""))


class Mint(unittest.TestCase):
    def test_inflation(self):
        for c in fixture("mint")["inflation"]:
            rate = cli("mint", c["genesis_unix_nanos"], c["block_unix_nanos"])
            self.assertEqual(int(rate), scaled(c["inflation_rate"]))

    def test_provision(self):
        for c in fixture("mint")["provision"]:
            out = cli("mint", c["previous_unix_nanos"], c["current_unix_nanos"],
                      scaled(c["annual_provisions"]), invalid=c["error"])
            self.assertEqual(out.decode(), c["amount"])
