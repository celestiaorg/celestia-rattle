"""Pass governance proposals and compare their execution with Go."""

import hashlib

from protocol import msg, num
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg, coin

GOV = bech32(hashlib.sha256(b"gov").digest()[:20])


def run(name, build, adjust=None, queries=(), logs=True, versions=(9, 10, 11), extra=None):
    """Vote on proposals of one block, so that one EndBlock executes them.

    build(a, b, validator, version) returns one list of messages for each
    proposal. extra(a, b, validator, tx) returns the transactions of the
    blocks that follow the submission.
    """
    validator = None
    for version in versions:

        def configure(g, a, b):
            nonlocal validator
            operator = g["genutil"]["gen_txs"][0]["body"]["messages"][0]
            validator = operator["validator_address"].encode()
            p = g["gov"]["params"]
            p["min_deposit"][0]["amount"] = "1000"
            p["voting_period"] = "2s"
            p["expedited_voting_period"] = "1s"
            p["quorum"] = "0.000001000000000000"
            if adjust:
                adjust(g, a, b)

        def scenario(a, b, keys, tx, legacy):
            delegate = msg(1, a) + msg(2, validator) + msg(3, coin(200000))
            delegate = any_msg(b"/cosmos.staking.v1beta1.MsgDelegate", delegate)

            def submit(i, messages):
                body = b"".join(msg(1, m) for m in messages)
                body += msg(2, coin(1000)) + msg(3, a) + msg(5, b"t") + msg(6, b"s")
                vote = num(1, i) + msg(2, a) + num(3, 1)
                return tx(
                    0,
                    i,
                    any_msg(b"/cosmos.gov.v1.MsgSubmitProposal", body),
                    any_msg(b"/cosmos.gov.v1.MsgVote", vote),
                    gas=900000,
                )

            proposals = build(a, b, validator, version)
            txs = [submit(i, p) for i, p in enumerate(proposals, 1)]
            # The deposit of an idle proposal lets the module spend coins and
            # still refund the others.
            idle = msg(1, proposals[0][0]) + msg(2, coin(900)) + msg(3, a)
            idle = any_msg(
                b"/cosmos.gov.v1.MsgSubmitProposal", idle + msg(5, b"t") + msg(6, b"s")
            )
            txs.append(tx(0, len(txs) + 1, idle))
            blocks = [[tx(0, 0, delegate)], txs]
            blocks += extra(a, b, validator, tx) if extra else []
            blocks += [[]] * (6 - len(blocks))
            listed = msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals"))
            return blocks, None, lambda h: [listed, *queries]

        compare(
            "v9-empty" if version == 9 else "empty",
            scenario,
            configure,
            recorded=name,
            version=version,
            logs=logs,
        )
