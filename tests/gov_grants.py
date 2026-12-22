"""Successful and rolled-back grant mutations by the governance module."""

from hashlib import sha256

from delegate_gas import delegate
from protocol import fields, msg, num
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg, coin


def run(net):
    op = None

    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        params = g["gov"]["params"]
        params["min_deposit"][0]["amount"] = "10000"
        params.update(
            voting_period="2s",
            expedited_voting_period="1s",
            quorum="0.000001000000000000",
        )

    def scenario(a, b, keys, tx, legacy):
        gov = bech32(sha256(b"gov").digest()[:20])
        auth = b"/cosmos.authz.v1beta1."
        fee = b"/cosmos.feegrant.v1beta1."
        pair = msg(1, gov) + msg(2, b)
        url = b"/cosmos.bank.v1beta1.MsgSend"
        generic = any_msg(auth + b"GenericAuthorization", msg(1, url))
        grant = any_msg(auth + b"MsgGrant", pair + msg(3, msg(1, generic)))
        revoke = any_msg(auth + b"MsgRevoke", pair + msg(3, url))
        basic = any_msg(fee + b"BasicAllowance", msg(1, coin(10000)))
        allow = any_msg(fee + b"MsgGrantAllowance", pair + msg(3, basic))
        remove = any_msg(fee + b"MsgRevokeAllowance", pair)
        prune = [
            any_msg(auth + b"MsgPruneExpiredGrants", msg(1, gov)),
            any_msg(fee + b"MsgPruneAllowances", msg(1, gov)),
        ]
        proposals = [
            [grant, allow, allow],
            [grant, allow],
            [revoke, remove, revoke],
            prune,
            [revoke, remove],
            [remove],
        ]
        cases = [[tx(0, 0, delegate(a, op, 200000))]]
        for i, actions in enumerate(proposals, 1):
            proposal = any_msg(
                b"/cosmos.gov.v1.MsgSubmitProposal",
                b"".join(msg(1, item) for item in actions)
                + msg(2, coin(10000))
                + msg(3, a)
                + msg(5, b"grants")
                + msg(6, b"summary"),
            )
            vote = any_msg(b"/cosmos.gov.v1.MsgVote", num(1, i) + msg(2, a) + num(3, 1))
            cases.extend([[tx(0, i, proposal, vote)], [], []])
        probes = [
            msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals")),
            msg(6, msg(1, msg(1, b)) + msg(2, auth + b"Query/GranteeGrants")),
            msg(6, msg(1, msg(1, b)) + msg(2, fee + b"Query/Allowances")),
        ]
        return cases, [0] * 7, lambda h: probes

    records = compare(net, scenario, configure)
    passed = [
        b"proposal_passed" in event
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for k, event in fields(next(fields(r))[1])
        if k == 1 and b"active_proposal" in event
    ]
    assert passed == [False, True, False, True, True, False], passed


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
