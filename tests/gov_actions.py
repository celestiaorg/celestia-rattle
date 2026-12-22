"""Test voting and deposits made by a passed proposal on another proposal."""

from hashlib import sha256
from delegate_gas import delegate
from protocol import fields, msg, num
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg, coin


def run(net, nested=False):
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        p = g["gov"]["params"]
        p["min_deposit"][0]["amount"] = "10000"
        p.update(
            voting_period="2s",
            expedited_voting_period="1s",
            quorum="0.000001000000000000",
        )

    def scenario(a, b, keys, tx, legacy):
        gov = bech32(sha256(b"gov").digest()[:20])

        def action(method, body=b"", old=False, target=1):
            version = b"v1beta1" if old else b"v1"
            return any_msg(
                b"/cosmos.gov." + version + b".Msg" + method,
                num(1, target) + msg(2, gov) + body,
            )

        def proposal(n, items, proposer=a):
            return any_msg(
                b"/cosmos.gov.v1.MsgSubmitProposal",
                b"".join(msg(1, v) for v in items)
                + msg(2, coin(n))
                + msg(3, proposer)
                + msg(4, b"metadata")
                + msg(5, b"title")
                + msg(6, b"summary"),
            )

        yes = action(b"Vote", num(3, 1))
        old = action(b"Vote", num(3, 2), True)
        split = action(
            b"VoteWeighted",
            b"".join(
                msg(3, num(1, i) + msg(2, b"0.500000000000000000")) for i in (1, 3)
            ),
        )
        spend = any_msg(
            b"/cosmos.distribution.v1beta1.MsgCommunityPoolSpend",
            msg(1, gov) + msg(2, gov) + msg(3, coin(20000)),
        )
        fund = any_msg(
            b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
            msg(1, coin(100000)) + msg(2, a),
        )
        deposit = action(b"Deposit", msg(3, coin(9000)))
        cancel = action(b"CancelProposal")
        actions = [
            [yes],
            [spend, deposit, yes, cancel],
            [spend, deposit, yes, old, split],
            [action(b"Deposit", msg(3, coin(500)), True)],
            [action(b"VoteWeighted")],
            [action(b"Deposit", msg(3, coin(1000)), target=999)],
        ]
        if nested:
            text = any_msg(
                b"/cosmos.gov.v1beta1.TextProposal",
                msg(1, b"title") + msg(2, b"description"),
            )
            old_submit = any_msg(
                b"/cosmos.gov.v1beta1.MsgSubmitProposal",
                msg(1, text) + msg(2, coin(1000)) + msg(3, gov),
            )
            child = proposal(1000, [spend], gov)
            cancel_child = action(b"CancelProposal", target=4)
            actions = [
                [spend, child, yes],
                [spend, child],
                [cancel_child],
                [old_submit],
                [action(b"Deposit")],
                [proposal(1000, [fund], gov)],
            ]
        cases = [
            [tx(0, 0, delegate(a, validator, 200000), fund, proposal(1000, [spend]))]
        ]
        for i, items in enumerate(actions, 1):
            vote = any_msg(
                b"/cosmos.gov.v1.MsgVote",
                num(1, i + 1 + int(nested and i >= 3)) + msg(2, a) + num(3, 1),
            )
            cases.extend([[tx(0, i, proposal(10000, items), vote)], [], []])
        probes = [msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals"))]
        probes.extend(
            msg(6, msg(1, num(1, 1)) + msg(2, b"/cosmos.gov.v1.Query/" + method))
            for method in (b"Votes", b"Deposits")
        )
        return cases, [0] * 7, lambda h: probes

    records = compare(net, scenario, configure)
    results = [
        dict(fields(pair))[2]
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for k, e in fields(next(fields(r))[1])
        if k == 1 and b"active_proposal" in e
        for t, pair in fields(e)
        if t == 2 and dict(fields(pair))[1] == b"proposal_result"
    ]
    if nested:
        assert (
            results
            == [b"proposal_failed"]
            + [b"proposal_passed"] * 2
            + [b"proposal_failed"] * 3
        ), results
        return
    assert (
        results
        == [b"proposal_failed"] * 2
        + [b"proposal_passed", b"proposal_rejected"]
        + [b"proposal_failed"] * 3
    ), results


if __name__ == "__main__":
    run("v9-empty", True)
    for net in ("empty", "v9-empty"):
        run(net)
