"""Governance parameter validation on voted proposals at EndBlock."""

import hashlib

from protocol import fields, msg, num
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg, coin


def params(tag=0, value=None):
    values = {
        1: coin(100),
        2: num(1, 600),
        3: num(1, 90),
        4: b"0.33",
        5: b"0.5",
        6: b"0.334",
        7: b"0",
        8: b"0.5",
        10: num(1, 3),
        11: b"0.667",
        12: coin(300),
        16: b"0.001",
    }
    if tag:
        values[tag] = value
    return b"".join(msg(k, v) for k, v in sorted(values.items()) if v is not None)


def run(net, module="gov"):
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        p = g["gov"]["params"]
        p["min_deposit"][0]["amount"] = "1000"
        p["voting_period"] = "2s"
        p["expedited_voting_period"] = "1s"
        p["quorum"] = "0.000001000000000000"

    bad = [
        (1, None),
        (12, None),
        (1, coin(0)),
        (12, coin(99)),
        (2, None),
        (4, None),
        (4, b"-0.1"),
        (4, b"1.5"),
        (4, b".2"),
        (4, b"1..1"),
        (4, b"0.1234567890123456789"),
        (4, b"no"),
        (5, b"0"),
        (5, b"2"),
        (11, b"0"),
        (11, b"1.2"),
        (11, b"0.4999"),
        (6, b"-0.01"),
        (6, b"2"),
        (3, None),
        (3, b""),
        (10, None),
        (10, num(1, 2**64 - 3600)),
        (10, num(1, 90)),
        (7, b"-0.1"),
        (7, b"2"),
        (8, b"-0.1"),
        (8, b"1.01"),
        (9, b"bad"),
    ]

    url = b"/cosmos.gov.v1.MsgUpdateParams"
    updates = [params(*pair) for pair in bad + [()]]
    if module == "blob":
        url = b"/celestia.blob.v1.MsgUpdateBlobParams"
        updates = [
            b"",
            num(2, 2),
            num(1, 8),
            num(1, 8) + num(2, 3),
            num(1, 8) + num(2, 1024),
            num(1, 9) + num(2, 512),
        ]

    denied = []
    if module == "staking":
        url = b"/cosmos.staking.v1beta1.MsgUpdateParams"

        def stake(
            seconds=337 * 3600,
            nanos=0,
            validators=100,
            entries=7,
            denom=b"utia",
            rate=b"0",
        ):
            return (
                msg(
                    1,
                    num(1, seconds % 2**64) + (num(2, nanos % 2**64) if nanos else b""),
                )
                + num(2, validators)
                + num(3, entries)
                + num(4, 100)
                + msg(5, denom)
                + msg(6, rate)
            )

        denied = [
            b"",
            stake(seconds=-3600),
            stake(nanos=1),
            stake(nanos=-1),
            stake(seconds=0, nanos=500),
            stake(denom=b" "),
            stake(denom=b"x"),
        ]
        updates = [
            stake(validators=0),
            stake(entries=0),
            stake(rate=b"-1"),
            stake(rate=b"1500000000000000000"),
            stake(rate=b"50000000000000000"),
        ]

    def scenario(a, b, keys, tx, legacy):
        gov = bech32(hashlib.sha256(b"gov").digest()[:20])
        delegate = any_msg(
            b"/cosmos.staking.v1beta1.MsgDelegate",
            msg(1, a) + msg(2, validator) + msg(3, coin(200000)),
        )

        def submit(i, p):
            action = any_msg(url, msg(1, gov) + msg(2, p))
            proposal = any_msg(
                b"/cosmos.gov.v1.MsgSubmitProposal",
                msg(1, action)
                + msg(2, coin(1000))
                + msg(3, a)
                + msg(5, b"update")
                + msg(6, b"parameters"),
            )
            vote = any_msg(b"/cosmos.gov.v1.MsgVote", num(1, i) + msg(2, a) + num(3, 1))
            return tx(0, i, proposal, vote)

        txs = [submit(1, p) for p in denied] + [
            submit(i, p) for i, p in enumerate(updates, 1)
        ]
        query = [
            msg(6, msg(2, b"/cosmos.gov.v1.Query/" + name))
            for name in (b"Proposals", b"Params")
        ]
        query.append(msg(6, msg(2, b"/celestia.blob.v1.Query/Params")))
        query.append(msg(6, msg(2, b"/cosmos.staking.v1beta1.Query/Params")))
        return (
            [[tx(0, 0, delegate)], txs] + [[]] * 8,
            [0] + ([4, 4, 4, 2, 4, 4, 4] if denied else []) + [0] * len(updates),
            lambda h: query,
        )

    if module == "gov":
        # The reason of a failed proposal is state, and Go has another text for
        # too many decimal places. An empty deposit period is not in the list:
        # Go v0.52 writes a memory address into its reason.
        return compare(net, scenario, configure, recorded="gov-params")
    records = compare(net, scenario, configure)
    events = [
        event
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, event in fields(next(fields(r))[1])
        if tag == 1 and b"active_proposal" in event
    ]
    assert len(events) == len(updates)
    assert (
        all(b"proposal_failed" in e for e in events[:-1])
        and b"proposal_passed" in events[-1]
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
        run(net, "blob")
        run(net, "staking")
