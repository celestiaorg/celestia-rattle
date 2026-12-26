"""Route passed proposals through bank and distribution with wide payouts."""

import hashlib

from protocol import fields, msg, num
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg, coin


def run(net, kind, delegated=False):
    n = 2**196 + 77
    validator = None
    solo_client = kind in (
        "ack",
        "timeout",
        "close",
        "freeze",
        "update",
        "rotate",
        "channel-close",
        "open-ack",
        "connection-ack",
        "connection-confirm",
        "ica-delivery",
        "ica-panic",
        "ica-warp",
        "ica-escrow",
        "ica-open",
        "ica-ack",
        "ica-cancel",
        "ica-receipt",
        "ica-timeout",
        "open-confirm",
    )
    if kind == "client-upgrade":
        from signed_client_upgrade import fixture

        bootstrap, messages, proofs = fixture(net)
    if solo_client:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from signed_forwarding import settlement, escrow

        key = Ed25519PrivateKey.generate()
        now = 1750000000000000000

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        if kind == "evidence":
            from submit_evidence import configure as evidence

            evidence(g, a, b)
        if kind in ("transfer", "channels"):
            from signed_transfer_errors import configure as configure_ibc

            configure_ibc(g, a, b)
        if kind == "client-upgrade":
            bootstrap(g, a, b)
        if kind == "localhost":
            from localhost_packets import configure as configure_local

            configure_local(g, a, b)
        if solo_client:
            escrow(g, a, b, key.public_key().public_bytes_raw(), now)
            if kind.startswith("ica-"):
                from ica_upgrade import host

                host(g, b)
                if kind in ("ica-escrow", "ica-warp", "ica-panic"):
                    g["interchainaccounts"]["host_genesis_state"]["params"][
                        "allow_messages"
                    ] = ["*"]
                if kind in ("ica-delivery", "ica-escrow", "ica-warp", "ica-panic"):
                    g["interchainaccounts"]["host_genesis_state"][
                        "interchain_accounts"
                    ] = [
                        dict(
                            connection_id="connection-0",
                            port_id="icacontroller-owner",
                            account_address=b.decode(),
                        )
                    ]
        p = g["gov"]["params"]
        p["min_deposit"][0]["amount"] = str(n)
        p["voting_period"] = "2s"
        p["expedited_voting_period"] = "1s"
        p["quorum"] = "0.000001000000000000"
        next(row for row in g["bank"]["balances"] if row["address"] == a.decode())[
            "coins"
        ][-1]["amount"] = str(10 * n + 1000000)
        supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
        supply["amount"] = str(int(supply["amount"]) + 10 * n)

    def scenario(a, b, keys, tx, legacy):
        gov = bech32(hashlib.sha256(b"gov").digest()[:20])
        other = bech32(bytes([32]) * 20)

        def propose(deposit, *items):
            return any_msg(
                b"/cosmos.gov.v1.MsgSubmitProposal",
                b"".join(msg(1, m) for m in items)
                + msg(2, coin(deposit))
                + msg(3, a)
                + msg(5, b"payout")
                + msg(6, b"summary"),
            )

        delegate = any_msg(
            b"/cosmos.staking.v1beta1.MsgDelegate",
            msg(1, a) + msg(2, validator) + msg(3, coin(200000)),
        )
        fund = any_msg(
            b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
            msg(1, coin(2 * n)) + msg(2, a),
        )

        def vote(i):
            return any_msg(b"/cosmos.gov.v1.MsgVote", num(1, i) + msg(2, a) + num(3, 1))

        def spend(to, *coins):
            return any_msg(
                b"/cosmos.distribution.v1beta1.MsgCommunityPoolSpend",
                msg(1, gov) + msg(2, to) + b"".join(msg(3, c) for c in coins),
            )

        def pay(to, x):
            return msg(1, to) + msg(2, coin(x))

        def multi(total):
            return any_msg(
                b"/cosmos.bank.v1beta1.MsgMultiSend",
                msg(1, pay(gov, total))
                + msg(2, pay(other, n // 8))
                + msg(2, pay(b, n // 8)),
            )

        send = any_msg(
            b"/cosmos.bank.v1beta1.MsgSend",
            msg(1, gov) + msg(2, b) + msg(3, coin(n // 4)),
        )
        cases = [[tx(0, 0, delegate), tx(0, 1, fund)]]
        if kind == "blob":
            from genesis_blobs import cases as declarations

            payments = {
                k: batch[0][-1][1]
                for k, batch, _ in declarations(gov, b, None)
                if k in ("pay", "v1", "zero")
            }
            actions = [[payments["pay"]], [payments["v1"], payments["zero"]]]
        elif kind == "bank":
            actions = [[spend(gov, coin(n)), multi(2 * (n // 8))], [send], [multi(n)]]
        elif kind == "queries":
            from safe_queries import request

            account = b"/cosmos.auth.v1beta1.Query/Account"
            balance = b"/cosmos.bank.v1beta1.Query/Balance"
            good = request(
                gov, (account, msg(1, gov)), (balance, msg(1, gov) + msg(2, b"utia"))
            )
            missing = request(gov, (account, msg(1, other)))
            actions = [
                [missing],
                [good],
                [spend(other, coin(10000)), missing],
                [request(gov, (b"/unknown", b""))],
                [request(gov, (balance, b"bad"))],
                [missing, good],
            ]
        elif kind == "evidence":
            from submit_evidence import SUBMIT, EQUIV, record

            def report(data):
                body = msg(1, gov)
                if data is not None:
                    body += msg(2, any_msg(EQUIV, data))
                return any_msg(SUBMIT, body)

            actions = [
                [spend(gov, coin(n)), report(entry)]
                for entry in [
                    None,
                    record(height=0),
                    record(power=0),
                    record(cons=b""),
                    record(),
                    record(height=2),
                ]
            ]
        elif kind in ("validator", "commission"):
            from signed_registration import register
            from signed_rewards import operator
            from cryptography.hazmat.primitives.asymmetric.ed25519 import (
                Ed25519PrivateKey as ValidatorKey,
            )

            validator_key = ValidatorKey.generate().public_key().public_bytes_raw()
            create = register(gov, validator_key, amount=b"2000000")
            op = operator(gov)
            edit = any_msg(
                b"/cosmos.staking.v1beta1.MsgEditValidator",
                msg(1, msg(1, b"updated")) + msg(2, op),
            )
            signal = any_msg(
                b"/celestia.signal.v1.MsgSignalVersion", msg(1, op) + num(2, 11)
            )
            attempt = any_msg(b"/celestia.signal.v1.MsgTryUpgrade", msg(1, gov))
            unjail = any_msg(b"/cosmos.slashing.v1beta1.MsgUnjail", msg(1, op))
            provider = any_msg(
                b"/celestia.valaddr.v1.MsgSetFibreProviderInfo",
                msg(1, op) + msg(2, b"node.example.org:9090"),
            )
            provision = [] if legacy else [provider]
            payment = spend(gov, coin(3000000))
            actions = [
                [signal],
                [payment, create, edit, signal, *provision, create],
                [payment, create],
                [edit, signal, *provision, unjail],
                [edit, signal, *provision, attempt],
                [create],
            ]
            if kind == "commission":
                commission = any_msg(
                    b"/cosmos.distribution.v1beta1.MsgWithdrawValidatorCommission",
                    msg(1, op),
                )
                reward = any_msg(
                    b"/cosmos.distribution.v1beta1.MsgDepositValidatorRewardsPool",
                    msg(1, gov) + msg(2, op) + msg(3, coin(100000)),
                )
                actions = [
                    [commission],
                    [payment, create, reward],
                    [commission, create],
                    [commission],
                    [commission],
                    [reward, commission],
                ]
        elif kind in ("ica-delivery", "ica-escrow", "ica-warp", "ica-panic"):
            from base64 import b64encode
            from ica_packets import receive
            from signed_transfer_errors import send as transfer
            from test_bank import send as payment

            def deliver(seq, *items):
                raw = b"".join(msg(1, item) for item in items)
                return receive(
                    key,
                    gov,
                    seq + 7,
                    seq,
                    b'{"type":1,"data":"' + b64encode(raw) + b'"}',
                )

            pay = payment(b, a, 27)
            over = payment(b, a, 2000000)
            stake = any_msg(
                b"/cosmos.staking.v1beta1.MsgDelegate",
                msg(1, b) + msg(2, validator) + msg(3, coin(320000)),
            )
            missing = transfer(gov, chan=b"channel-22")
            one = deliver(1, pay)
            two = deliver(2, pay, over)
            three = deliver(3, stake, pay)
            if kind == "ica-escrow":
                deposit = any_msg(
                    b"/celestia.fibre.v1.MsgDepositToEscrow",
                    msg(1, b) + msg(2, coin(50000)),
                )
                withdraw = any_msg(
                    b"/celestia.fibre.v1.MsgRequestWithdrawal",
                    msg(1, b) + msg(2, coin(30000)),
                )
                one = deliver(1, deposit)
                two = deliver(2, withdraw, over)
                three = deliver(3, withdraw)
            if kind == "ica-warp":
                from ica_execution import warp_setup
                from signed_warp import identifier, deliver as process

                setup, create, enroll, raw, mailbox, _ = warp_setup(b, keys[1])
                token = identifier(b"router_app", 2)
                one = deliver(1, *setup)
                two = deliver(2, create, over)
                three = deliver(3, create, enroll, process(b, mailbox, raw))
            actions = [[one, missing], [one], [two], [three, missing], [three]]
            if kind == "ica-delivery":
                # The packet is routable as a message, but no module owns
                # this destination. Fail only the proposal and retry.
                unbound = two.replace(msg(4, b"icahost"), msg(4, b"unbound"), 1)
                assert unbound != two
                actions.insert(2, [unbound])
            if kind == "ica-panic":
                from submit_evidence import EQUIV, SUBMIT, record

                evidence = any_msg(
                    SUBMIT, msg(1, b) + msg(2, any_msg(EQUIV, record(height=2)))
                )
                actions[0] = [deliver(1, pay, evidence)]
        elif kind.startswith("ica-"):
            from ica_upgrade import actions as upgrade_actions
            from signed_transfer_errors import send as transfer

            from ica_cancel import cancel

            later = 1_800_000_000_000_000_000
            steps = upgrade_actions(
                key,
                gov,
                b,
                kind[4:],
                proof_time=later if kind == "ica-timeout" else now,
            )
            if kind == "ica-cancel":
                steps = [steps[0], cancel(key, gov, 3, empty=True)]
            if kind == "ica-receipt":
                steps = [*steps[:2], cancel(key, gov, 5)]
            if kind == "ica-timeout":
                steps = [steps[0], cancel(key, gov, 3, timeout=True, proof_time=later)]
            missing = transfer(gov, chan=b"channel-22")
            actions = [
                [steps[0], missing],
                [steps[0]],
                [steps[1], missing],
                *[[step] for step in steps[1:]],
            ]
            if kind == "ica-receipt":
                actions = [[steps[0]], [steps[1]], [steps[2]]]
                actions.insert(-1, [cancel(key, gov, 5, empty=True)])
                actions.insert(-1, [steps[-1], missing])
        elif kind == "client-upgrade":
            upgrade, _, _ = messages(gov)
            actions = [
                [upgrade(cp=proofs[2])],
                [upgrade(sp=proofs[3])],
                [upgrade(), upgrade()],
                [upgrade()],
                [upgrade()],
            ]
        elif kind == "clients":
            from signed_client_errors import execution

            clients, _, _ = execution(gov, b, keys, lambda who, seq, item: item, legacy)
            solo = clients[2][0]
            frozen = clients[1][0]
            tm = clients[5][0]

            def connect(client):
                peer = msg(1, b"07-tendermint-2") + msg(3, msg(1, b"ibc"))
                return any_msg(
                    b"/ibc.core.connection.v1.MsgConnectionOpenInit",
                    msg(1, client) + msg(2, peer) + msg(5, gov),
                )

            actions = [
                [solo, frozen],
                [solo, connect(b"06-solomachine-0")],
                [tm, connect(b"07-tendermint-1")],
                [connect(b"06-solomachine-0"), frozen],
            ]
        elif kind in ("ack", "timeout", "close"):
            from signed_transfer_errors import send as transfer

            relay = settlement(
                a, b, key, now, kind != "ack", on_close=kind == "close", signer=gov
            )
            missing = transfer(gov, chan=b"channel-22")
            from settlement_proofs import changed

            invalid = settlement(
                a,
                b,
                key,
                now,
                kind != "ack",
                on_close=kind == "close",
                signer=gov,
                alter=lambda seq, raw: (
                    changed(raw) if seq == (2 if kind == "close" else 1) else raw
                ),
            )
            actions = [[invalid], [relay, missing], [relay], [relay]]
        elif kind == "localhost":
            from localhost_packets import handshake, payments
            from signed_transfer_errors import send as transfer

            pay, recv, ack, _ = payments(gov, b)
            invalid = payments(gov, b, proof=b"incorrect")[1]
            missing = transfer(gov, chan=b"channel-22")
            actions = [
                handshake(gov),
                [spend(gov, coin(17000)), pay],
                [invalid],
                [recv, ack, missing],
                [recv, ack],
            ]
        elif kind == "prune":
            from signed_prune import prune

            actions = [
                [prune(gov, 4), prune(gov, 1, channel=b"channel-9")],
                [prune(gov, 4)],
                [prune(gov, 20)],
                [prune(gov, 2)],
            ]
        elif kind in (
            "open-ack",
            "open-confirm",
            "connection-ack",
            "connection-confirm",
        ):
            if kind.startswith("connection-"):
                from connection_handshake import handshake
            else:
                from channel_handshake import handshake
            from signed_transfer_errors import send as transfer

            responder = kind.endswith("-confirm")
            first, second = handshake(key, gov, responder)
            _, invalid = handshake(key, gov, responder, 3 if responder else 2)
            missing = transfer(gov, chan=b"channel-22")
            actions = [
                [first, second, missing],
                [first, invalid],
                [first],
                [second],
                [second],
            ]
        elif kind == "channel-close":
            from signed_transfer_errors import send as transfer
            from signed_close import close

            init, confirm, invalid, absent = close(a, b, key, now, gov)
            missing = transfer(gov, chan=b"channel-22")
            actions = [
                [init],
                [invalid],
                [absent],
                [confirm, missing],
                [confirm],
                [confirm],
            ]
        elif kind == "rotate":
            from signed_transfer_errors import send as transfer

            def rotate(old, new, seq, div, next_div):
                public = any_msg(
                    b"/cosmos.crypto.ed25519.PubKey",
                    msg(1, new.public_key().public_bytes_raw()),
                )
                value = msg(1, public) + msg(2, next_div)
                doc = (
                    num(1, seq)
                    + num(2, now + seq)
                    + msg(3, div)
                    + msg(4, b"solomachine:header")
                    + msg(5, value)
                )
                signature = msg(1, num(1, 1) + msg(2, old.sign(doc)))
                header = any_msg(
                    b"/ibc.lightclients.solomachine.v3.Header",
                    num(1, now + seq)
                    + msg(2, signature)
                    + msg(3, public)
                    + msg(4, next_div),
                )
                return any_msg(
                    b"/ibc.core.client.v1.MsgUpdateClient",
                    msg(1, b"06-solomachine-0") + msg(2, header) + msg(3, gov),
                )

            other_key = Ed25519PrivateKey.generate()
            first = rotate(key, other_key, 1, b"tester", b"rotated")
            second = rotate(other_key, key, 2, b"rotated", b"third")
            missing = transfer(gov, chan=b"channel-22")
            actions = [[first, second, missing], [first], [first], [second]]
        elif kind in ("freeze", "update"):
            from signed_misbehaviour import evidence_for
            from signed_transfer_errors import send as transfer

            action = b"UpdateClient" if kind == "update" else b"SubmitMisbehaviour"
            signed, evidence = evidence_for(key, gov, action)
            invalid = evidence(left=signed(b"one", corrupt=True))
            missing = transfer(gov, chan=b"channel-22")
            actions = [[invalid], [evidence(), missing], [evidence()], [evidence()]]
        elif kind == "channels":
            from signed_transfer_errors import send as transfer

            ch = (
                num(1, 1)
                + num(2, 1)
                + msg(3, msg(1, b"transfer"))
                + msg(4, b"connection-0")
                + msg(5, b"ics20-1")
            )
            channel = any_msg(
                b"/ibc.core.channel.v1.MsgChannelOpenInit",
                msg(1, b"transfer") + msg(2, ch) + msg(3, gov),
            )
            fail = transfer(gov, chan=b"channel-22")
            actions = [
                [channel, fail],
                [channel],
                [channel, channel, fail],
                [channel, channel],
            ]
        elif kind == "transfer":
            from signed_transfer_errors import send as transfer

            packet = transfer(gov, amount=str(n // 5).encode())
            missing = transfer(gov, chan=b"channel-22")
            disable = any_msg(
                b"/ibc.applications.transfer.v1.MsgUpdateParams",
                msg(1, gov) + msg(2, num(2, 1)),
            )
            actions = [
                [spend(gov, coin(n)), packet, missing],
                [spend(gov, coin(n)), packet],
                [packet, transfer(gov, timeout=1)],
                [disable, packet],
                [packet, packet],
            ]
        elif kind == "redelegate":
            from cryptography.hazmat.primitives.asymmetric import ed25519
            from signed_registration import register
            from signed_rewards import operator
            from delegate_gas import delegate as bond
            from redelegate_gas import move

            pub = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
            cases[0].append(tx(1, 0, register(b, pub)))
            dst = operator(b)
            move_out = move(gov, validator, dst, 50000)
            move_back = move(gov, dst, validator, 10000)
            actions = [
                [spend(gov, coin(200000)), bond(gov, validator, 200000)],
                [move_out, move_back],
                [move_out],
                [move_back],
                [move(gov, validator, validator, 1)],
            ]
        elif kind == "staking":
            from cancel_gas import cancel
            from delegate_gas import delegate as bond
            from undelegate_gas import unbond

            stake = bond(gov, validator, 200000)
            remove = unbond(gov, validator, 120000)
            bad = unbond(gov, validator, 300000)
            claim = any_msg(
                b"/cosmos.distribution.v1beta1.MsgWithdrawDelegatorReward",
                msg(1, gov) + msg(2, validator),
            )
            actions = [
                [spend(gov, coin(200000)), stake, bad],
                [spend(gov, coin(200000)), stake],
                [claim, remove, bad],
                [claim, remove],
                [cancel(gov, validator, 30000, height=12)],
            ]
        elif kind == "withdraw":

            def change(to):
                return any_msg(
                    b"/cosmos.distribution.v1beta1.MsgSetWithdrawAddress",
                    msg(1, gov) + msg(2, to),
                )

            claim = any_msg(
                b"/cosmos.distribution.v1beta1.MsgWithdrawDelegatorReward",
                msg(1, gov) + msg(2, validator),
            )
            actions = [
                [change(other)],
                [change(b), claim],
                [change(gov)],
                [claim],
                [change(b)],
            ]
        elif kind == "hyperlane":
            from signed_warp import identifier

            def call(module, name, body=b""):
                return any_msg(
                    b"/hyperlane." + module + b".v1.Msg" + name, msg(1, gov) + body
                )

            ism = identifier(b"router_ism")
            hook = identifier(b"router_post_dispatch")
            mailbox = identifier(b"hyperlane")
            security = call(b"core.interchain_security", b"CreateNoopIsm")
            noop = call(b"core.post_dispatch", b"CreateNoopHook")
            create = call(
                b"core", b"CreateMailbox", num(2, 5) + msg(3, ism) + msg(4, hook)
            )
            token = call(
                b"warp", b"CreateCollateralToken", msg(2, mailbox) + msg(3, b"utia")
            )
            transfer = call(b"core", b"SetMailbox", msg(2, mailbox) + msg(6, b))
            actions = [
                [security, create],
                [security, noop, create, token],
                [transfer, transfer],
                [transfer],
                [transfer],
            ]
        elif kind == "vesting":

            def vest(recipient, x, start=1791955755):
                return any_msg(
                    b"/cosmos.vesting.v1beta1.MsgCreateVestingAccount",
                    msg(1, gov)
                    + msg(2, recipient)
                    + msg(3, coin(x))
                    + num(4, 1792155755)
                    + num(6, start),
                )

            actions = [
                [spend(gov, coin(n)), vest(other, n // 3), vest(b, n // 3)],
                [spend(gov, coin(n)), vest(other, n // 3)],
                [vest(other, n // 3)],
                [vest(b, n, 1792155756)],
            ]
        elif kind == "funding":

            def community(amount):
                return any_msg(
                    b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
                    msg(1, coin(amount)) + msg(2, gov),
                )

            def rewards(op, amount):
                return any_msg(
                    b"/cosmos.distribution.v1beta1.MsgDepositValidatorRewardsPool",
                    msg(1, gov) + msg(2, op) + msg(3, coin(amount)),
                )

            actions = [
                [spend(gov, coin(n)), community(n // 4), rewards(validator, n // 4)],
                [community(n // 8), rewards(b"bad", 1)],
                [rewards(validator, n)],
                [community(0)],
                [community(n // 8)],
            ]
        else:
            actions = [
                [spend(other, coin(n))],
                [spend(b, coin(n // 2)), spend(other, coin(n + 1))],
                [spend(bech32(hashlib.sha256(b"mint").digest()[:20]), coin(10))],
                [spend(b)],
                [spend(b, coin(0))],
                [spend(b"bad", coin(1))],
            ]
        gas = (
            1000000
            if delegated or kind.startswith("ica-")
            else 600000
            if kind in ("localhost", "client-upgrade", "validator")
            else 300000
        )
        for i, items in enumerate(actions, 1):
            if delegated:
                items = [
                    any_msg(
                        b"/cosmos.authz.v1beta1.MsgExec",
                        msg(1, gov) + b"".join(msg(2, item) for item in items),
                    )
                ]
            proposal = tx(0, i + 1, propose(n, *items), vote(i), gas=gas)
            cases.extend([[proposal], [], []])
        probes = [
            msg(6, msg(2, url))
            for url in (
                b"/cosmos.gov.v1.Query/Proposals",
                b"/cosmos.distribution.v1beta1.Query/CommunityPool",
            )
        ]
        probes.extend(
            msg(
                6,
                msg(2, b"/cosmos.bank.v1beta1.Query/AllBalances")
                + msg(1, msg(1, user)),
            )
            for user in (b, other, gov)
        )
        if solo_client or kind in (
            "clients",
            "channels",
            "localhost",
            "client-upgrade",
        ):
            probes.extend(
                msg(6, msg(2, b"/ibc.core." + path))
                for path in (
                    b"client.v1.Query/ClientStates",
                    b"connection.v1.Query/Connections",
                    b"channel.v1.Query/Channels",
                )
            )
        if kind in ("transfer", "ack", "timeout", "close", "localhost"):
            probes.extend(
                [
                    msg(
                        6,
                        msg(
                            2,
                            b"/ibc.applications.transfer.v1.Query/TotalEscrowForDenom",
                        )
                        + msg(1, msg(1, b"utia")),
                    ),
                    msg(
                        6,
                        msg(2, b"/ibc.core.channel.v1.Query/PacketCommitments")
                        + msg(1, msg(1, b"transfer") + msg(2, b"channel-0")),
                    ),
                ]
            )
        if kind == "ica-warp":
            probes.extend(
                msg(
                    6,
                    msg(1, msg(1, token))
                    + msg(2, b"/hyperlane.warp.v1.Query/" + method),
                )
                for method in (b"Token", b"BridgedSupply", b"RemoteRouters")
            )
        if kind == "ica-escrow":
            probes.extend(
                msg(6, msg(1, msg(1, b)) + msg(2, path))
                for path in (
                    b"/celestia.fibre.v1.Query/EscrowAccount",
                    b"/celestia.fibre.v1.Query/Withdrawals",
                )
            )
        if kind in ("staking", "redelegate"):
            probes.extend(
                msg(
                    6,
                    msg(1, msg(1, gov) + msg(2, validator))
                    + msg(2, b"/cosmos.staking.v1beta1.Query/" + method),
                )
                for method in [b"Delegation", b"UnbondingDelegation"]
            )
        if kind == "withdraw":
            probes.append(
                msg(
                    6,
                    msg(1, msg(1, gov))
                    + msg(
                        2,
                        b"/cosmos.distribution.v1beta1.Query/DelegatorWithdrawAddress",
                    ),
                )
            )
        if kind in ("validator", "commission"):
            probes.extend(
                [
                    msg(6, msg(2, b"/celestia.signal.v1.Query/GetUpgrade")),
                    msg(
                        6,
                        msg(1, num(1, 11))
                        + msg(2, b"/celestia.signal.v1.Query/VersionTally"),
                    ),
                    msg(
                        6,
                        msg(1, msg(1, op))
                        + msg(2, b"/cosmos.staking.v1beta1.Query/Validator"),
                    ),
                    msg(
                        6, msg(2, b"/celestia.valaddr.v1.Query/AllBondedFibreProviders")
                    ),
                ]
            )
        if kind == "vesting":
            probes.extend(
                msg(6, msg(1, msg(1, other)) + msg(2, path))
                for path in [
                    b"/cosmos.auth.v1beta1.Query/Account",
                    b"/cosmos.bank.v1beta1.Query/SpendableBalances",
                ]
            )
        return cases, [0] * (len(actions) + len(cases[0])), lambda h: probes

    if kind == "localhost":
        # The reason of a failed proposal is state, and celestia-rs shortens it.
        return compare(net, scenario, configure, recorded="gov-localhost")
    records = compare(net, scenario, configure)
    events = [
        event
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, event in fields(next(fields(r))[1])
        if tag == 1 and b"active_proposal" in event
    ]
    passed = [b"proposal_passed" in e for e in events]
    assert (
        passed
        == {
            "prune": [False] * 4,
            "connection-ack": [False, False, True, True, False],
            "connection-confirm": [False, False, True, True, False],
            "open-ack": [False, False, True, True, False],
            "open-confirm": [False, False, True, True, False],
            "channel-close": [False] * 4 + [True, False],
            "rotate": [False, True, False, True],
            "freeze": [False, False, True, False],
            "update": [False, False, True, False],
            "ack": [False, False, True, True],
            "timeout": [False, False, True, True],
            "close": [False, False, True, True],
            "transfer": [False, True, False, False, True],
            "ica-panic": [False, True, True, False, True],
            "ica-delivery": [False, True, False, True, False, True],
            "ica-warp": [False, True, True, False, True],
            "ica-escrow": [False, True, True, False, True],
            "ica-open": [False, True, False, True, True],
            "ica-ack": [False, True, False, True],
            "ica-cancel": [False, True, False, True],
            "ica-receipt": [True, True, False, False, True],
            "ica-timeout": [False, True, False, True],
            "client-upgrade": [False, False, False, True, False],
            "clients": [False, True, True, False],
            "channels": [False, True, False, True],
            "blob": [True, True],
            "bank": [True, True, False],
            "commission": [False, True, False, True, False, True],
            "queries": [False, True, True, False, False, True],
            "evidence": [False] * 6,
            "validator": [False, False, True, False, True, False],
            "staking": [False, True, False, True, True],
            "redelegate": [True, False, True, False, False],
            "withdraw": [True, False, True, False, True],
            "hyperlane": [False, True, False, True, False],
            "community": [True] + [False] * 5,
            "vesting": [False, True, False, False],
            "funding": [True, False, False, False, True],
        }[kind]
    ), passed
    return records


KINDS = (
    "bank",
    "validator",
    "evidence",
    "queries",
    "commission",
    "transfer",
    "localhost",
    "open-ack",
    "open-confirm",
    "connection-ack",
    "connection-confirm",
    "channel-close",
    "rotate",
    "freeze",
    "update",
    "ack",
    "timeout",
    "close",
    "clients",
    "client-upgrade",
    "ica-delivery",
    "ica-panic",
    "ica-warp",
    "ica-open",
    "ica-ack",
    "ica-cancel",
    "ica-receipt",
    "ica-timeout",
    "channels",
    "community",
    "funding",
    "vesting",
    "hyperlane",
    "withdraw",
    "staking",
    "redelegate",
)

if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["--delegated"]:
        for kind in ("blob", *KINDS):
            print(kind, flush=True)
            run("v9-empty", kind, True)
    else:
        run("empty", "ica-escrow")
        run("v9-empty", "blob")
        for net in ("empty", "v9-empty"):
            for kind in KINDS:
                run(net, kind)
