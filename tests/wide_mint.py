"""Check annual provision precision and the minted fee balance after large genesis allocations."""

from signed_scenario import compare
from protocol import msg
from test_bank import send


def run(net, amount):
    def configure(g, a, b):
        g["bank"]["balances"][-2]["coins"][-1]["amount"] = str(amount + 1000000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + amount)

    def scenario(a, b, keys, tx, legacy):
        def probe(h):
            return [
                msg(6, msg(2, b"/celestia.mint.v1.Query/AnnualProvisions")),
                msg(
                    6,
                    msg(2, b"/cosmos.bank.v1beta1.Query/SupplyOf")
                    + msg(1, msg(1, b"utia")),
                ),
            ]

        return [[tx(0, 0, send(a, b, 1000))], [], []], [0], probe

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for amount in (10**23, 2**90):
            run(net, amount)
