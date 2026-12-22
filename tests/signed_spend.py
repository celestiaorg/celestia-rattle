"""Exercise EndBlock proposal execution with signed delegator votes."""

import hashlib

from protocol import fields, msg, num
from signed_check import bech32
from signed_scenario import compare
from test_bank import send


def coin(n):
    return msg(1, b"utia") + msg(2, str(n).encode())


def any_msg(url, body):
    return msg(1, url) + msg(2, body)


def check(net):
    validators = []

    def configure(g, a, b):
        validators.append(
            g["genutil"]["gen_txs"][0]["body"]["messages"][0][
                "validator_address"
            ].encode()
        )
        p = g["gov"]["params"]
        p["min_deposit"][0]["amount"] = "10000"
        p["voting_period"] = "2s"
        p["expedited_voting_period"] = "1s"
        p["quorum"] = "0.000001000000000000"

    def scenario(a, b, keys, tx, legacy):
        gov = bech32(hashlib.sha256(b"gov").digest()[:20])
        delegate = any_msg(
            b"/cosmos.staking.v1beta1.MsgDelegate",
            msg(1, a) + msg(2, validators[0]) + msg(3, coin(200000)),
        )
        fund = any_msg(
            b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
            msg(1, coin(50000)) + msg(2, b),
        )

        def propose(*items):
            body = (
                b"".join(msg(1, m) for m in items)
                + msg(2, coin(10000))
                + msg(3, a)
                + msg(5, b"fund")
                + msg(6, b"summary")
            )
            return any_msg(b"/cosmos.gov.v1.MsgSubmitProposal", body)

        def spend(n):
            return any_msg(
                b"/cosmos.distribution.v1beta1.MsgCommunityPoolSpend",
                msg(1, gov) + msg(2, b) + msg(3, coin(n)),
            )

        def vote(i):
            return any_msg(b"/cosmos.gov.v1.MsgVote", num(1, i) + msg(2, a) + num(3, 1))

        disable = any_msg(
            b"/cosmos.bank.v1beta1.MsgSetSendEnabled",
            msg(1, gov) + msg(2, msg(1, b"utia")),
        )
        cases = [[tx(0, 0, delegate), tx(1, 0, fund)]]
        for i, proposal in enumerate(
            [
                propose(spend(1000)),
                propose(spend(2000), spend(10**12)),
                propose(send(gov, b, 1)),
                propose(disable, send(gov, b, 1)),
                propose(spend(1)),
            ],
            1,
        ):
            cases.extend([[tx(0, i, proposal, vote(i))], [], []])
        queries = [
            msg(6, msg(2, url))
            for url in (
                b"/cosmos.gov.v1.Query/Proposals",
                b"/cosmos.distribution.v1beta1.Query/CommunityPool",
            )
        ]
        return cases, [0] * 7, lambda h: queries

    replies = compare(net, scenario, configure)
    events = [
        data
        for q, r, _ in replies
        if next(fields(q))[0] == 20
        for k, data in fields(next(fields(r))[1])
        if k == 1 and b"active_proposal" in data
    ]
    assert len(events) == 5
    assert b"proposal_passed" in events[0] and b"proposal_passed" in events[4]
    assert b"community pool does not have sufficient" in events[1]
    assert b"insufficient funds" in events[2]
    assert b"transfers are currently disabled" in events[3]


if __name__ == "__main__":
    for name in ("empty", "v9-empty"):
        check(name)
