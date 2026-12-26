"""Exercise EndBlock proposal execution with signed delegator votes."""

import hashlib

from protocol import fields, msg, num
from signed_check import bech32
from signed_scenario import compare
from test_bank import send
from signed_warp import identifier


def coin(n):
    return msg(1, b"utia") + msg(2, str(n).encode())


def any_msg(url, body):
    return msg(1, url) + msg(2, body)


MINFEE = b"/celestia.minfee.v1.MsgUpdateMinfeeParams"


def price(who, n):
    return any_msg(MINFEE, msg(1, who) + msg(2, msg(1, str(n).encode())))


IBC = [
    (b"core.client", b"ClientParams", msg(1, b"07-tendermint")),
    (b"core.connection", b"ConnectionParams", num(1, 2000000000)),
    (b"core.channel", b"ChannelParams", msg(1, num(2, 60000000000))),
    (b"applications.transfer", b"Params", num(1, 1)),
    (
        b"applications.interchain_accounts.host",
        b"Params",
        num(1, 1) + msg(2, b"/cosmos.bank.v1beta1.MsgSend"),
    ),
]


def ibc_update(who, name, p):
    return any_msg(b"/ibc." + name + b".v1.MsgUpdateParams", msg(1, who) + msg(2, p))


def check(net, parameters="spend"):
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
        proposals = [
            propose(spend(1000)),
            propose(spend(2000), spend(10**12)),
            propose(send(gov, b, 1)),
            propose(disable, send(gov, b, 1)),
            propose(spend(1)),
        ]
        if parameters == "ibc-invalid":
            invalid = [
                (0, msg(1, b"*") + msg(1, b"07-tendermint")),
                (0, msg(1, b" ")),
                (0, msg(1, b"foo") * 2),
                (1, b""),
                (2, msg(1, msg(1, num(2, 2)) + num(2, 10))),
                (2, msg(1, msg(1, b""))),
                (4, msg(2, b"msg") + msg(2, b" ")),
            ]
            cases = [
                [
                    tx(1, 0, ibc_update(b, IBC[k][0], p)),
                    tx(0, i, propose(ibc_update(gov, IBC[k][0], p))),
                ]
                for i, (k, p) in enumerate(invalid)
            ]
            return (
                cases,
                [c for k, _ in invalid for c in (35 if k == 2 else 1, 12)],
                lambda h: [],
            )
        if parameters == "ibc":
            updates = [ibc_update(gov, name, raw) for name, _, raw in IBC]
            proposals = [
                propose(*updates),
                propose(ibc_update(gov, IBC[3][0], b""), spend(10**12)),
                propose(
                    ibc_update(gov, IBC[3][0], b""), ibc_update(gov, IBC[0][0], b"")
                ),
            ]
            cases = [
                [tx(0, 0, delegate), tx(1, 0, fund)],
                [tx(0, 1, proposals[0], vote(1))],
                [],
                [],
                [tx(0, 2, proposals[1], vote(2))],
                [],
                [],
                [tx(0, 3, proposals[2], vote(3))],
                [],
                [],
            ]
            cases.extend(
                [
                    [tx(1, i, ibc_update(b, name, raw))]
                    for i, (name, _, raw) in enumerate(IBC, 1)
                ]
            )
            return (
                cases,
                [0] * 5 + [2] * 5,
                lambda h: [
                    msg(6, msg(2, b"/ibc." + name + b".v1.Query/" + path))
                    for name, path, _ in IBC
                ],
            )
        if parameters == "warp":
            mailbox = identifier(b"hyperlane")

            def call(url, data=b""):
                return any_msg(b"/hyperlane.core." + url, msg(1, b) + data)

            setup = [
                call(b"interchain_security.v1.MsgCreateNoopIsm"),
                call(b"post_dispatch.v1.MsgCreateNoopHook"),
                call(
                    b"v1.MsgCreateMailbox",
                    num(2, 5)
                    + msg(3, identifier(b"router_ism"))
                    + msg(4, identifier(b"router_post_dispatch")),
                ),
            ]

            def native(d, owner=gov, box=mailbox):
                return any_msg(
                    b"/hyperlane.warp.v1.MsgCreateNativeSyntheticToken",
                    msg(1, owner) + msg(2, box) + msg(3, d),
                )

            cases = [
                [tx(0, 0, delegate), tx(1, 0, *setup), tx(1, 1, native(b"ugold", b))]
            ]
            enroll = any_msg(
                b"/hyperlane.warp.v1.MsgEnrollRemoteRouter",
                msg(1, gov)
                + msg(2, identifier(b"router_app", 2))
                + msg(3, num(1, 6) + msg(2, b"0x" + b"ab" * 32) + msg(3, b"1000")),
            )
            proposals = [
                propose(native(b"usilver"), native(b"utia")),
                propose(native(b"ugold"), enroll),
                propose(native(b"ugold", box=identifier(b"hyperlane", 0, 7))),
                propose(native(b"ubronze")),
            ]
        if parameters == "keepers":

            def update(module, raw):
                return any_msg(
                    b"/cosmos." + module + b".v1beta1.MsgUpdateParams",
                    msg(1, gov) + msg(2, raw),
                )

            auth = b"".join(num(i, v) for i, v in enumerate([500, 8, 11, 600, 1150], 1))
            dist = (
                msg(1, b"50000000000000000") + msg(2, b"0") + msg(3, b"0") + num(4, 1)
            )
            slash = (
                num(1, 500)
                + msg(2, b"500000000000000000")
                + msg(3, num(1, 300))
                + msg(4, b"20000000000000000")
                + msg(5, b"1000000000000000")
            )
            proposals = [
                propose(update(b"auth", auth)),
                propose(update(b"distribution", dist)),
                propose(update(b"slashing", slash)),
                propose(update(b"auth", auth + num(2, 0))),
                propose(
                    update(b"distribution", msg(1, b"30000000000000000")),
                    update(b"slashing", num(1, 0) + slash[len(num(1, 500)) :]),
                ),
                propose(
                    update(
                        b"distribution",
                        msg(1, b"1000000000000000001") + msg(2, b"0") + msg(3, b"0"),
                    )
                ),
            ]
        if parameters == "minfee":
            proposals = [propose(price(gov, n)) for n in [10**15, 0, 5 * 10**16]]
        for i, proposal in enumerate(proposals, 1):
            cases.extend([[tx(0, i, proposal, vote(i))], [], []])
        if parameters == "minfee":
            cases.extend([[], [tx(1, 1, send(b, a, 5))]])
        queries = [
            msg(6, msg(2, url))
            for url in (
                b"/cosmos.gov.v1.Query/Proposals",
                b"/celestia.minfee.v1.Query/Params",
                b"/celestia.minfee.v1.Query/NetworkMinGasPrice",
                b"/cosmos.auth.v1beta1.Query/Params",
                b"/cosmos.distribution.v1beta1.Query/Params",
                b"/cosmos.slashing.v1beta1.Query/Params",
                b"/cosmos.distribution.v1beta1.Query/CommunityPool",
            )
        ]
        if parameters == "warp":
            queries.append(msg(6, msg(2, b"/hyperlane.warp.v1.Query/Tokens")))
            if legacy:
                return cases, [0, 0] + [2] * (len(proposals) + 1), lambda h: queries
            return cases, [0, 0, 1] + [0] * len(proposals), lambda h: queries
        codes = [0] * (len(proposals) + 2)
        if parameters == "minfee":
            codes.append(13)
        return cases, codes, lambda h: queries

    replies = compare(net, scenario, configure, reference=parameters != "spend")
    if replies is None:
        return
    events = [
        data
        for q, r, _ in replies
        if next(fields(q))[0] == 20
        for k, data in fields(next(fields(r))[1])
        if k == 1 and b"active_proposal" in data
    ]
    if parameters == "ibc-invalid":
        assert not events
        return
    if parameters == "ibc":
        assert (
            len(events) == 3
            and b"proposal_passed" in events[0]
            and b"proposal_failed" in events[1]
            and b"proposal_passed" in events[2]
        )
        return
    if parameters == "warp":
        if net.startswith("v9-"):
            assert not events
            return
        assert len(events) == 4
        assert b"denom utia already exists" in events[0]
        assert b"proposal_passed" in events[1] and b"proposal_passed" in events[3]
        assert b"failed to find mailbox" in events[2]
        return
    if parameters == "minfee":
        assert len(events) == 3 and all(b"proposal_passed" in x for x in events)
        return
    if parameters == "keepers":
        assert len(events) == 6
        assert all(b"proposal_passed" in x for x in events[:3])
        assert all(b"proposal_failed" in x for x in events[3:])
        return
    assert len(events) == 5
    assert b"proposal_passed" in events[0] and b"proposal_passed" in events[4]
    assert b"community pool does not have sufficient" in events[1]
    assert b"insufficient funds" in events[2]
    assert b"transfers are currently disabled" in events[3]


def unauthorized(a, b, keys, tx, legacy):
    messages = [
        any_msg(
            b"/cosmos." + module + b".v1beta1.MsgUpdateParams", msg(1, a) + msg(2, b"")
        )
        for module in (b"auth", b"distribution", b"slashing")
    ]
    messages.append(
        any_msg(
            b"/cosmos.distribution.v1beta1.MsgCommunityPoolSpend",
            msg(1, a) + msg(2, b) + msg(3, coin(1)),
        )
    )
    messages.append(price(a, 1))
    return (
        [[tx(0, i, m)] for i, m in enumerate(messages)],
        [1, 13, 13, 13, 4],
        lambda h: [],
    )


if __name__ == "__main__":
    for name in ("empty", "v9-empty"):
        compare(name, unauthorized)
        check(name, "ibc-invalid")
        check(name, "ibc")
        check(name, "warp")
        check(name, "minfee")
        check(name, "keepers")
        check(name)
