"""Multi-currency governance thresholds, voting activation and settlement."""

from gov_cancel import action
from protocol import fields, msg, num
from signed_gov import destination, proposal
from signed_scenario import compare


def coins(tag, **amounts):
    return b"".join(
        msg(tag, msg(1, d.encode()) + msg(2, str(n).encode()))
        for d, n in sorted(amounts.items())
    )


def run(net, dest, expire=False):
    def configure(g, a, b):
        destination(dest)(g, a, b)
        params = g["gov"]["params"]
        params["min_deposit"].insert(0, {"denom": "atom", "amount": "500"})
        params["min_initial_deposit_ratio"] = "0.100000000000000000"
        params["min_deposit_ratio"] = "0.050000000000000000"
        if expire:
            params["max_deposit_period"] = "2s"
            params["voting_period"] = "2s"
            params["expedited_voting_period"] = "1s"
            params["burn_vote_quorum"] = True
            params["burn_proposal_deposit_prevote"] = True
        params["proposal_cancel_ratio"] = "0.250000000000000000"

    def scenario(a, b, keys, tx, legacy):
        def submit(**amounts):
            p = dict(fields(proposal(a, 0)))
            return msg(1, p[1]) + msg(
                2, p[2].replace(msg(3, a), coins(2, **amounts) + msg(3, a))
            )

        def deposit(who, **amounts):
            return action(b"Deposit", who, coins(3, **amounts))

        cases = [
            [tx(0, 0, submit(utia=100000))],
            [tx(0, 1, submit(atom=50, utia=10000))],
            [tx(0, 2, deposit(a, atom=24, utia=4999))],
            [tx(0, 3, deposit(a, foo=1))],
            [tx(1, 0, deposit(b, utia=90001))],
            [tx(0, 4, deposit(a, atom=453))],
            [tx(0, 5, action(b"CancelProposal", a))],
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
        if expire:
            cases = [
                [
                    tx(0, 0, submit(atom=50, utia=10000)),
                    tx(0, 1, submit(atom=500, utia=100000)),
                ]
            ] + [[]] * 9
            return cases, [0, 0], lambda h: probes
        return cases, [16, 0, 16, 23, 0, 0, 0], lambda h: probes

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, "", True)
        for dest in ("", "distribution", "account"):
            run(net, dest)
