"""Check annual provision precision and the minted fee balance after large genesis allocations."""

from signed_scenario import compare
from protocol import msg
from test_bank import send


def run(net, amount, denomination="utia"):
    validator = None

    def configure(g, a, b):
        nonlocal validator
        g["mint"]["bond_denom"] = denomination
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        g["bank"]["balances"][-2]["coins"][-1]["amount"] = str(amount + 1000000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + amount)

    def scenario(a, b, keys, tx, legacy):
        def probe(h):
            def rewards(method, data=b""):
                return msg(
                    6,
                    msg(2, b"/cosmos.distribution.v1beta1.Query/" + method)
                    + msg(1, data),
                )

            return [
                rewards(b"CommunityPool"),
                rewards(b"ValidatorOutstandingRewards", msg(1, validator)),
                rewards(b"ValidatorCommission", msg(1, validator)),
                msg(6, msg(2, b"/celestia.mint.v1.Query/AnnualProvisions")),
                msg(
                    6,
                    msg(2, b"/cosmos.bank.v1beta1.Query/SupplyOf")
                    + msg(1, msg(1, denomination.encode())),
                ),
            ]

        large = amount // 2
        return (
            [[tx(0, 0, send(a, b, large))], [tx(1, 0, send(b, a, large))], []],
            [0, 0],
            probe,
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for amount in (10**23, 2**90, 2**129, 2**150, 2**180, 2**220, 2**254):
            run(net, amount)
