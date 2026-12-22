"""Imported governance indexes, proposal deadlines, voting and module balances."""

from hashlib import sha256

from import_grants import when
from protocol import fields, frame, msg, num, oracle
from signed_check import bech32, execute
from signed_scenario import compare
from signed_spend import any_msg


def run(net, start, scale=1):
    def configure(g, a, b):
        def coins(n):
            return [{"denom": "utia", "amount": str(n * scale)}]

        module = bech32(sha256(b"gov").digest()[:20]).decode()
        bank = g["bank"]
        bank["balances"].append(dict(address=module, coins=coins(61000)))
        supply = bank["supply"][1]
        supply["amount"] = str(int(supply["amount"]) + 61000 * scale)

        def proposal(i, status, t):
            voting = status != "DEPOSIT_PERIOD"
            return dict(
                id=str(i),
                messages=[
                    {
                        "@type": "/cosmos.bank.v1beta1.MsgSend",
                        "from_address": module,
                        "to_address": b.decode(),
                        "amount": [{"denom": "utia", "amount": "1"}],
                    }
                ],
                status="PROPOSAL_STATUS_" + status,
                final_tally_result=dict(
                    yes_count="0",
                    no_count="0",
                    abstain_count="0",
                    no_with_veto_count="0",
                ),
                submit_time=when(start - 50),
                deposit_end_time=when(start + t if not voting else start - 10),
                total_deposit=coins(i * 10000),
                voting_start_time=when(start - 20) if voting else None,
                voting_end_time=when(start + t) if voting else None,
                metadata='{"title":"example"}',
                title='A "title"',
                summary="notes",
                proposer=a.decode(),
                expedited=False,
                failed_reason="invalid" if i == 4 else "",
            )

        gov = g["gov"]
        gov.update(
            starting_proposal_id="5",
            constitution='Example\n"constitution"',
            proposals=[
                proposal(1, "DEPOSIT_PERIOD", 3),
                proposal(2, "VOTING_PERIOD", 5),
                proposal(3, "VOTING_PERIOD", 100),
                proposal(4, "FAILED", -50),
            ],
            deposits=[
                dict(proposal_id=str(i), depositor=a.decode(), amount=coins(i * 10000))
                for i in [1, 2, 3]
            ]
            + [dict(proposal_id="3", depositor=b.decode(), amount=coins(1000))],
            votes=[
                dict(
                    proposal_id=str(i),
                    voter=a.decode(),
                    metadata="imported",
                    options=[
                        dict(option="VOTE_OPTION_YES", weight="0.600000000000000000"),
                        dict(
                            option="VOTE_OPTION_ABSTAIN", weight="0.400000000000000000"
                        ),
                    ],
                )
                for i in [2, 3]
            ],
        )

    def scenario(a, b, keys, tx, legacy):
        def queries(h):
            return [
                msg(6, msg(1, num(1, i)) + msg(2, b"/cosmos.gov.v1.Query/" + method))
                for method in [b"Proposal", b"Votes", b"Deposits", b"TallyResult"]
                for i in range(1, 5)
            ]

        vote = any_msg(b"/cosmos.gov.v1.MsgVote", num(1, 3) + msg(2, b) + num(3, 3))
        return [[], [tx(1, 0, vote)], [], [], []], [0], queries

    records = compare(net, scenario, configure)
    replies = [
        dict(fields(next(fields(r))[1]))
        for q, r, _ in records
        if next(fields(q))[0] == 6
    ]
    assert replies[-16].get(1, 0) != 0
    assert b"imported" in replies[-10][7]
    for n in (30000, 61000):
        amount = str(n * scale).encode()
        init = next(fields(records[0][0]))[1].replace(
            b'"' + amount + b'"', b'"' + str(int(amount) + 1).encode() + b'"'
        )
        req = msg(5, init)
        expected = next(fields(oracle(frame(req))[0][1]))
        got = execute([req])[0]
        assert expected[0] == 1 and expected == got, (expected, got)


if __name__ == "__main__":
    for scale in (1, 2**231 + 17):
        run("empty", 1791955755, scale)
        run("v9-empty", 1792048738, scale)
