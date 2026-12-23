"""Imported MsgExec grants over validator and governance state."""

from hashlib import sha256
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from delegate_gas import delegate
from gov_escrow import proposals
from ica_execution import as_json
from protocol import fields, msg, num
from signed_check import bech32
from signed_registration import register
from signed_rewards import operator
from signed_scenario import compare


def run(net, mode):
    gov = bech32(sha256(b"gov").digest()[:20])
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        start = 1791955755 if net == "empty" else 1792048738
        op = operator(a).decode()
        g["gov"]["params"]["min_deposit"][0]["amount"] = "10000"

        def action(url, **body):
            return {"@type": "/" + url, **body}

        if mode in ("authority", "direct"):
            from test_bank import send

            sender = a.decode()
            pay = as_json(send(a, b, 42))
            spend = action(
                "cosmos.distribution.v1beta1.MsgCommunityPoolSpend",
                authority=sender,
                recipient=b.decode(),
                amount=[dict(denom="utia", amount="12")],
            )
            bank = action(
                "cosmos.bank.v1beta1.MsgSetSendEnabled",
                authority=sender,
                send_enabled=[dict(denom="utia", enabled=False)],
            )
            update = action(
                "ibc.applications.transfer.v1.MsgUpdateParams",
                signer=sender,
                params=dict(send_enabled=False, receive_enabled=True),
            )
            auth = action("cosmos.auth.v1beta1.MsgUpdateParams", authority=sender)
            batches = [[spend], [pay, bank], [pay], [pay, update], [pay], [auth]]
        elif mode == "validator":
            pub = Ed25519PrivateKey.generate().public_key().public_bytes_raw()
            create = as_json(register(a, pub, amount=b"10000"))
            create["commission"] = dict(
                rate=str(10**17),
                max_rate=str(2 * 10**17),
                max_change_rate=str(5 * 10**16),
            )
            edit = action(
                "cosmos.staking.v1beta1.MsgEditValidator",
                validator_address=op,
                description=dict(moniker="updated"),
            )
            jail = action("cosmos.slashing.v1beta1.MsgUnjail", validator_addr=op)
            signal = action(
                "celestia.signal.v1.MsgSignalVersion",
                validator_address=op,
                version="11",
            )
            attempt = action("celestia.signal.v1.MsgTryUpgrade", signer=a.decode())
            provider = action(
                "celestia.valaddr.v1.MsgSetFibreProviderInfo",
                signer=op,
                host="node.example.org:9090",
            )
            extra = [] if net.startswith("v9") else [provider]
            batches = [
                [edit],
                [create, signal, *extra, create],
                [create],
                [edit, signal, *extra, jail],
                [edit, signal, *extra, attempt],
                [jail],
            ]
        elif mode == "circuit":
            from test_bank import send

            g["circuit"]["account_permissions"] = [
                dict(address=a.decode(), permissions=dict(level="LEVEL_SUPER_ADMIN"))
            ]
            target = "/cosmos.bank.v1beta1.MsgSend"

            def breaker(kind):
                return action(
                    "cosmos.circuit.v1.Msg" + kind + "CircuitBreaker",
                    authority=a.decode(),
                    msg_type_urls=[target],
                )

            grant = action(
                "cosmos.circuit.v1.MsgAuthorizeCircuitBreaker",
                granter=a.decode(),
                grantee=b.decode(),
                permissions=dict(level="LEVEL_SOME_MSGS", limit_type_urls=[target]),
            )
            trip = breaker("Trip")
            reset = breaker("Reset")
            pay = as_json(send(a, b, 10))
            batches = [
                [reset],
                [grant, trip, pay],
                [grant, trip],
                [reset, reset],
                [reset, pay],
                [reset],
            ]
        elif mode == "warp":
            from signed_warp import identifier

            def core(kind, **fields):
                return action("hyperlane.core." + kind, owner=a.decode(), **fields)

            ism = action(
                "hyperlane.core.interchain_security.v1.MsgCreateNoopIsm",
                creator=a.decode(),
            )
            hook = core("post_dispatch.v1.MsgCreateNoopHook")
            mailbox = core(
                "v1.MsgCreateMailbox",
                local_domain=5,
                default_ism=identifier(b"router_ism").decode(),
                default_hook=identifier(b"router_post_dispatch").decode(),
            )
            create = action(
                "hyperlane.warp.v1.MsgCreateSyntheticToken",
                owner=a.decode(),
                origin_mailbox=identifier(b"hyperlane").decode(),
            )
            enroll = action(
                "hyperlane.warp.v1.MsgEnrollRemoteRouter",
                owner=a.decode(),
                token_id=identifier(b"router_app", 2).decode(),
                remote_router=dict(
                    receiver_domain=6, receiver_contract="0x" + "ab" * 32, gas="1000"
                ),
            )
            missing = dict(
                create, origin_mailbox=identifier(b"hyperlane", 0, 9).decode()
            )
            batches = [
                [missing],
                [ism, hook, mailbox, missing],
                [ism, hook, mailbox],
                [create, enroll, missing],
                [create, enroll],
                [missing],
            ]
        elif mode == "ibc":
            from signed_forwarding import setup
            from signed_transfer_errors import send
            from base64 import b64encode

            pub = Ed25519PrivateKey.generate().public_key().public_bytes_raw()
            setup(g, a, b, pub, 1750000000000000000)

            def query(path):
                return action(
                    "ibc.applications.interchain_accounts.host.v1.MsgModuleQuerySafe",
                    signer=a.decode(),
                    requests=[dict(path=path, data=b64encode(msg(1, a)).decode())],
                )

            valid = query("/cosmos.bank.v1beta1.Query/AllBalances")
            invalid = query("/cosmos.bank.v1beta1.Query/Missing")
            transfer = as_json(send(a))
            missing = as_json(send(a, chan=b"channel-22"))
            batches = [
                [missing],
                [transfer, missing],
                [transfer, valid],
                [transfer, invalid],
                [valid, transfer],
                [invalid],
            ]
        else:

            def cast(n, option, version="v1"):
                return action(
                    f"cosmos.gov.{version}.MsgVote",
                    voter=a.decode(),
                    option=option,
                    proposal_id=str(n),
                )

            def deposit(n, version="v1"):
                return action(
                    f"cosmos.gov.{version}.MsgDeposit",
                    depositor=a.decode(),
                    proposal_id=str(n),
                    amount=[dict(denom="utia", amount="2000")],
                )

            split = action(
                "cosmos.gov.v1.MsgVoteWeighted",
                voter=a.decode(),
                proposal_id="6",
                options=[dict(option="VOTE_OPTION_YES", weight="1.0")],
            )
            cancel = action(
                "cosmos.gov.v1.MsgCancelProposal", proposer=a.decode(), proposal_id="99"
            )
            yes = cast(6, "VOTE_OPTION_YES", "v1beta1")
            no = cast(6, "VOTE_OPTION_NO")
            batches = [
                [cast(99, "VOTE_OPTION_YES")],
                [no, deposit(99)],
                [deposit(6), yes],
                [no, cancel],
                [deposit(6, "v1beta1"), split],
                [cancel],
            ]
        grants = sorted({m["@type"] for batch in batches for m in batch})
        g["authz"]["authorization"] = [
            dict(
                granter=a.decode(),
                grantee=gov.decode(),
                authorization=action(
                    "cosmos.authz.v1beta1.GenericAuthorization", msg=url
                ),
            )
            for url in grants
        ]
        actions = [
            [action("cosmos.authz.v1beta1.MsgExec", grantee=gov.decode(), msgs=batch)]
            for batch in batches
        ]
        if mode == "direct":
            actions = batches
        proposals(g, a, gov, start, actions, "delegated " + mode)

    def scenario(a, b, keys, tx, legacy):
        cases = [[tx(0, 0, delegate(a, validator, 200000))]] + [[] for _ in range(10)]

        def query(path, body=b""):
            return msg(6, msg(1, body) + msg(2, path))

        probes = [
            query(b"/cosmos.gov.v1.Query/Proposals"),
            query(b"/cosmos.gov.v1.Query/Votes", num(1, 6)),
            query(b"/cosmos.gov.v1.Query/Deposits", num(1, 6)),
            query(b"/cosmos.staking.v1beta1.Query/Validator", msg(1, operator(a))),
            query(b"/celestia.signal.v1.Query/VersionTally", num(1, 11)),
        ]
        if mode == "warp":
            from signed_warp import identifier

            probes.extend(
                query(
                    b"/hyperlane.warp.v1.Query/" + method,
                    msg(1, identifier(b"router_app", 2)),
                )
                for method in (b"Token", b"RemoteRouters")
            )
        if mode == "circuit":
            probes.extend(
                [
                    query(b"/cosmos.circuit.v1.Query/DisabledList"),
                    query(b"/cosmos.circuit.v1.Query/Account", msg(1, b)),
                ]
            )
        if mode == "ibc":
            probes.append(
                query(
                    b"/ibc.core.channel.v1.Query/PacketCommitments",
                    msg(1, b"transfer") + msg(2, b"channel-0"),
                )
            )
        if not legacy:
            probes.append(query(b"/celestia.valaddr.v1.Query/AllBondedFibreProviders"))
        return cases, [0], lambda h: probes

    records = compare(net, scenario, configure)
    passed = [
        b"proposal_passed" in e
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, e in fields(next(fields(r))[1])
        if tag == 1 and b"active_proposal" in e
    ]
    assert passed == [False, False, True, False, True, False], passed


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in (
            "validator",
            "voting",
            "warp",
            "ibc",
            "circuit",
            "authority",
            "direct",
        ):
            run(net, mode)
