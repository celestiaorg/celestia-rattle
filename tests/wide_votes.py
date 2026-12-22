"""Weighted delegation overrides and threshold decisions above 128 scaled bits."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from signed_scenario import compare
from signed_rewards import operator
from signed_registration import register
from delegate_gas import delegate
import hashlib
from signed_check import bech32
from signed_spend import price, coin
from signed_spend import any_msg
from protocol import msg, num, fields


def run(net, shortfall=False):
    amount = 10**21 + 1

    def configure(g, a, b):
        for entry in g["bank"]["balances"][-2:]:
            entry["coins"][-1]["amount"] = str(3 * amount + 1000000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + 6 * amount)
        p = g["gov"]["params"]
        p["min_deposit"][0]["amount"] = "10000"
        p["voting_period"] = "2s"
        p["expedited_voting_period"] = "1s"

    def scenario(a, b, keys, tx, legacy):
        pub = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()

        def proposal(a, n):
            if shortfall:
                # Spend one unit of the second proposal's deposit before its veto burns it.
                from signed_gov import proposal as spend

                return spend(a, n)
            gov = bech32(hashlib.sha256(b"gov").digest()[:20])
            return any_msg(
                b"/cosmos.gov.v1.MsgSubmitProposal",
                msg(1, price(gov, 5000000000000000))
                + msg(2, coin(n))
                + msg(3, a)
                + msg(5, b"title")
                + msg(6, b"summary"),
            )

        def ballot(i, who, *options):
            body = num(1, i) + msg(2, who)
            for n, weight in options:
                body += msg(3, num(1, n) + msg(2, weight.encode()))
            return any_msg(b"/cosmos.gov.v1.MsgVoteWeighted", body)

        cases = [
            [
                tx(1, 0, register(b, pub, amount=str(amount).encode())),
                tx(0, 0, delegate(a, operator(b), 2 * amount)),
            ],
            [tx(0, 1, proposal(a, 10000)), tx(0, 2, proposal(a, 10000))],
            [
                tx(0, 3, ballot(1, a, (1, "0.8"), (2, "0.2"))),
                tx(1, 1, ballot(1, b, (3, "1"))),
                tx(0, 4, ballot(2, a, (4, "1"))),
                tx(1, 2, ballot(2, b, (1, "1"))),
            ],
        ]

        def probe(h):
            if h < 2:
                return []
            return [
                msg(6, msg(1, num(1, i)) + msg(2, b"/cosmos.gov.v1.Query/" + name))
                for i in (1, 2)
                for name in (b"TallyResult", b"Proposal")
            ]

        if shortfall:
            return cases, [0] * 4, probe
        return cases + [[]] * 14, [0] * 8, probe

    records = compare(net, scenario, configure)
    if shortfall:
        errors = [
            dict(fields(body))[1]
            for _, reply, _ in records
            for tag, body in fields(reply)
            if tag == 1
        ]
        assert errors == [
            b"spendable balance 9999utia is smaller than 10000utia: insufficient funds",
            b"commit without finalized block: internal logic error",
        ]
        return
    for index, expected in [(-3, 3), (-1, 4)]:
        reply = dict(fields(next(fields(records[index][1]))[1]))
        prop = dict(fields(dict(fields(reply[7]))[1]))
        print(net, prop[1], prop[3])
        assert prop[3] == expected


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
        run(net, shortfall=True)
