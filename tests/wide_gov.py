"""Large initial and follow-up deposits, refunds, community fees and supply burns."""

from gov_cancel import action
from protocol import msg, num
from signed_gov import destination, proposal
from signed_scenario import compare
from signed_spend import coin


def run(net, dest):
    n = 2**249 + 37

    def configure(g, a, b):
        destination(dest)(g, a, b)
        g["gov"]["params"]["min_deposit"][0]["amount"] = str(3 * n)
        for row in g["bank"]["balances"][-2:]:
            row["coins"][-1]["amount"] = str(4 * n + 1000000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + 8 * n)

    def scenario(a, b, keys, tx, legacy):
        cases = [
            [tx(0, 0, proposal(a, n))],
            [tx(1, 0, action(b"Deposit", b, msg(3, coin(n))))],
            [tx(0, 1, action(b"Deposit", a, msg(3, coin(n))))],
            [tx(0, 2, action(b"CancelProposal", a))],
            [tx(0, 3, proposal(a, 6 * n))],
        ]
        probes = [
            msg(6, msg(1, body) + msg(2, b"/cosmos." + path))
            for path, body in [
                (b"gov.v1.Query/Proposal", num(1, 1)),
                (b"gov.v1.Query/Deposits", num(1, 1)),
                (b"bank.v1beta1.Query/AllBalances", msg(1, a)),
                (b"bank.v1beta1.Query/AllBalances", msg(1, b)),
                (b"bank.v1beta1.Query/TotalSupply", b""),
                (b"distribution.v1beta1.Query/CommunityPool", b""),
            ]
        ]
        return cases, [0, 0, 0, 0, 5], lambda h: probes

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for dest in ("", "distribution", "account"):
            run(net, dest)
