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

    def test_wide_provision(self):
        scale = 10**18
        year = 31_556_952_000_000_000

        def nearest(n, d):
            q, r = divmod(n, d)
            return q + (2*r > d or (2*r == d and q % 2 == 1))

        for elapsed in (1, year//2, year, 2**63-1):
            portion = nearest(elapsed * scale, year)
            for annual in ((2**256 - 1) * scale, 10**77 + 13, 2**144):
                want = nearest(annual * portion, scale) // scale
                self.assertEqual(int(cli("mint", 0, elapsed, annual)), want)
        # With a half-year portion the final decimal rounding step
        # can carry to an even integer exactly at a half-unit tie.
        for offset in (-2, -1, 0):
            whole = 2**140
            annual = 2 * whole * scale + offset
            want = whole - (offset == -2)
            self.assertEqual(int(cli("mint", 0, year//2, annual)), want)
