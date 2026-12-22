"""Circuit breaker changes in the same tally, permission grants and rollback."""

import hashlib

from delegate_gas import delegate
from protocol import fields, msg, num
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg, coin
from test_bank import send


def run(net):
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        p = g["gov"]["params"]
        p["min_deposit"][0]["amount"] = "10000"
        p["voting_period"] = "2s"
        p["expedited_voting_period"] = "1s"
        p["quorum"] = "0.000001000000000000"
        g["circuit"]["disabled_type_urls"] = []

    def scenario(a, b, keys, tx, legacy):
        gov = bech32(hashlib.sha256(b"gov").digest()[:20])
        bank = b"/cosmos.bank.v1beta1.MsgSend"
        multi = b"/cosmos.bank.v1beta1.MsgMultiSend"
        prefix = b"/cosmos.circuit.v1."

        def change(action, sender, *urls):
            return any_msg(
                prefix + b"Msg" + action + b"CircuitBreaker",
                msg(1, sender)
                + b"".join(msg(2 if action == b"Trip" else 3, url) for url in urls),
            )

        def submit(i, items):
            proposal = any_msg(
                b"/cosmos.gov.v1.MsgSubmitProposal",
                b"".join(msg(1, m) for m in items)
                + msg(2, coin(10000))
                + msg(3, a)
                + msg(5, b"update")
                + msg(6, b"breaker"),
            )
            vote = any_msg(b"/cosmos.gov.v1.MsgVote", num(1, i) + msg(2, a) + num(3, 1))
            return tx(0, i, proposal, vote)

        grant = any_msg(
            prefix + b"MsgAuthorizeCircuitBreaker",
            msg(1, gov) + msg(2, b) + msg(3, num(1, 1) + msg(2, bank)),
        )
        actions = [
            [change(b"Trip", gov, bank, multi)],
            [change(b"Reset", gov, bank, multi)],
            [grant, change(b"Trip", gov, bank), send(gov, b, 1)],
            [change(b"Reset", gov, bank)],
            [grant],
            [change(b"Trip", gov, bank, bank)],
        ]
        cases = [
            [tx(0, 0, delegate(a, validator, 200000))],
            [submit(i, items) for i, items in enumerate(actions, 1)],
        ] + [[]] * 7
        cases += [
            [tx(1, 0, change(b"Trip", b, bank))],
            [tx(1, 1, change(b"Reset", b, bank))],
        ]

        def probe(h):
            return [
                msg(6, msg(2, prefix + b"Query/DisabledList")),
                msg(6, msg(1, msg(1, b)) + msg(2, prefix + b"Query/Account")),
                msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals")),
            ]

        return cases, [0] * 9, probe

    records = compare(net, scenario, configure)
    events = [
        event
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, event in fields(next(fields(r))[1])
        if tag == 1 and b"active_proposal" in event
    ]
    assert [b"proposal_passed" in e for e in events] == [
        True,
        True,
        False,
        False,
        True,
        False,
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
