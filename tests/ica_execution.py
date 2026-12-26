"""Authenticate and execute ordered multi-message ICA packets in one cache."""

import json
from base64 import b64encode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_packets import receive
from ica_upgrade import HOST, NOW, host, version
from protocol import fields, msg, num
from signed_allowances import pack
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg, coin
from signed_transfer_errors import send as transfer
from test_bank import send


def as_json(any_raw):
    if not any_raw:
        return None
    any_fields = dict(fields(any_raw))
    url = any_fields[1].decode()
    data = any_fields[2]
    values = dict(fields(data))
    obj = {"@type": url}
    name = url.split(".")[-1]

    def amount(raw):
        c = dict(fields(raw))
        return {"denom": c[1].decode(), "amount": c[2].decode()}

    def row(raw):
        r = dict(fields(raw))
        return {"address": r[1].decode(), "coins": [amount(r[2])]}

    if name in (
        "MsgSoftwareUpgrade",
        "MsgCancelUpgrade",
        "MsgSetSendEnabled",
        "MsgUpdateParams",
        "MsgUpdateBlobParams",
        "MsgUpdateMinfeeParams",
        "MsgUpdateFibreParams",
        "MsgCommunityPoolSpend",
    ):
        attr = (
            "signer"
            if url.startswith("/ibc.") and ".channel." not in url
            else "authority"
        )
        obj[attr] = values[1].decode()
        if name == "MsgCommunityPoolSpend":
            obj.update(recipient=values[2].decode(), amount=[amount(values[3])])
    elif name == "MsgRecoverClient":
        obj.update(
            subjectClientId=values[1].decode(),
            substituteClientId=values[2].decode(),
            signer=values[3].decode(),
        )
    elif name in ("MsgChannelUpgradeInit", "MsgIBCSoftwareUpgrade"):
        obj["signer"] = values[4 if name == "MsgChannelUpgradeInit" else 3].decode()
    elif name == "MsgAuthorizeCircuitBreaker":
        permission = dict(fields(values[3]))
        obj.update(
            granter=values[1].decode(),
            grantee=values[2].decode(),
            permissions=dict(
                level=permission[1], limitTypeUrls=[permission[2].decode()]
            ),
        )
    elif name in ("MsgTripCircuitBreaker", "MsgResetCircuitBreaker"):
        obj.update(
            authority=values[1].decode(),
            msgTypeUrls=[v.decode() for tag, v in fields(data) if tag != 1],
        )
    elif name == "MsgSend":
        obj.update(
            from_address=values[1].decode(),
            toAddress=values[2].decode(),
            amount=[amount(values[3])],
        )
    elif name == "MsgTransfer":
        obj.update(
            sourcePort=values[1].decode(),
            sourceChannel=values[2].decode(),
            token=amount(values[3]),
            sender=values[4].decode(),
            receiver=values[5].decode(),
            timeoutHeight={},
            timeoutTimestamp=str(values[7]),
            memo=values[8].decode(),
        )
    elif name == "MsgSubmitProposal":
        obj.update(
            messages=[as_json(values[1])],
            initialDeposit=[amount(values[2])],
            proposer=values[3].decode(),
            metadata=values.get(4, b"").decode(),
            title=values[5].decode(),
            summary=values[6].decode(),
        )
    elif name == "MsgCancelProposal":
        obj.update(proposalId=str(values[1]), proposer=values[2].decode())
    elif name == "MsgVoteWeighted":
        obj.update(
            proposalId=str(values[1]),
            voter=values[2].decode(),
            metadata=values.get(4, b"").decode(),
            options=[
                dict(
                    option=dict(fields(row)).get(1, 0),
                    weight=dict(fields(row))[2].decode(),
                )
                for k, row in fields(data)
                if k == 3
            ],
        )
    elif name == "MsgDeposit":
        obj.update(
            proposal_id=str(values[1]),
            depositor=values[2].decode(),
            amount=[amount(values[3])],
        )
    elif name == "MsgVote":
        obj.update(
            proposalId=str(values[1]),
            voter=values[2].decode(),
            option=(
                "VOTE_OPTION_UNSPECIFIED",
                "VOTE_OPTION_YES",
                "VOTE_OPTION_ABSTAIN",
                "VOTE_OPTION_NO",
                "VOTE_OPTION_NO_WITH_VETO",
            )[values[3]],
            metadata=values.get(4, b"").decode(),
        )
    elif name == "MsgMultiSend":
        obj.update(
            inputs=[row(v) for k, v in fields(data) if k == 1],
            outputs=[row(v) for k, v in fields(data) if k == 2],
        )
    elif name == "MsgFundCommunityPool":
        obj.update(amount=[amount(values[1])], depositor=values[2].decode())
    elif name in ("MsgGrantAllowance", "MsgRevokeAllowance"):
        obj.update(granter=values[1].decode(), grantee=values[2].decode())
        if 3 in values:
            obj["allowance"] = as_json(values[3])
    elif name == "MsgWithdrawValidatorCommission":
        obj.update(validatorAddress=values[1].decode())
    elif name == "MsgUnjail":
        obj.update(validatorAddr=values[1].decode())
    elif name == "MsgDepositValidatorRewardsPool":
        obj.update(
            depositor=values[1].decode(),
            validatorAddress=values[2].decode(),
            amount=[amount(values[3])],
        )
    elif name in ("MsgCreateValidator", "MsgEditValidator"):
        obj["description"] = dict(moniker=dict(fields(values[1]))[1].decode())
        if name == "MsgCreateValidator":
            pk = dict(fields(values[6]))
            obj.update(
                validator_address=values[5].decode(),
                value=amount(values[7]),
                minSelfDelegation=values[3].decode(),
                commission=dict(rate="0.1", max_rate="0.2", maxChangeRate="0.05"),
                pubkey={
                    "@type": pk[1].decode(),
                    "key": b64encode(dict(fields(pk[2]))[1]).decode(),
                },
            )
        else:
            obj.update(validatorAddress=values[2].decode())
            if 3 in values:
                obj.update(commission_rate="0.11")
    elif name in ("MsgPruneExpiredGrants", "MsgPruneAllowances"):
        obj.update(pruner=values[1].decode())
    elif name == "MsgCreateVestingAccount":
        obj.update(
            fromAddress=values[1].decode(),
            to_address=values[2].decode(),
            amount=[amount(values[3])],
            endTime=str(values[4]),
            start_time=str(values[6]),
            delayed=bool(values.get(5)),
        )
    elif name in ("MsgDepositToEscrow", "MsgRequestWithdrawal"):
        obj.update(signer=values[1].decode(), amount=amount(values[2]))
    elif name == "MsgSignalVersion":
        obj.update(validatorAddress=values[1].decode(), version=str(values[2]))
    elif name == "MsgTryUpgrade":
        obj.update(signer=values[1].decode())
    elif name == "MsgSetFibreProviderInfo":
        obj.update(signer=values[1].decode(), host=values[2].decode())
    elif name == "MsgCreateNoopIsm":
        obj.update(creator=values[1].decode())
    elif name == "MsgCreateNoopHook":
        obj.update(owner=values[1].decode())
    elif name == "MsgCreateMailbox":
        obj.update(
            owner=values[1].decode(),
            localDomain=values[2],
            defaultIsm=values[3].decode(),
            default_hook=values[4].decode(),
        )
    elif name == "MsgCreateMerkleTreeHook":
        obj.update(owner=values[1].decode(), mailboxId=values[2].decode())
    elif name == "MsgSetMailbox":
        obj.update(
            owner=values[1].decode(),
            mailboxId=values[2].decode(),
            requiredHook=values[5].decode(),
        )
    elif name == "MsgCreateSyntheticToken":
        obj.update(owner=values[1].decode(), originMailbox=values[2].decode())
    elif name == "MsgEnrollRemoteRouter":
        remote = dict(fields(values[3]))
        obj.update(
            owner=values[1].decode(),
            tokenId=values[2].decode(),
            remoteRouter=dict(
                receiverDomain=remote[1],
                receiverContract=remote[2].decode(),
                gas=remote[3].decode(),
            ),
        )
    elif name == "MsgProcessMessage":
        obj.update(
            mailboxId=values[1].decode(),
            relayer=values[2].decode(),
            metadata=values[3].decode(),
            message=values[4].decode(),
        )
    elif name == "MsgRemoteTransfer":
        obj.update(
            sender=values[1].decode(),
            tokenId=values[2].decode(),
            destinationDomain=values[3],
            recipient=values[4].decode(),
            amount=values[5].decode(),
            customHookId=values[6].decode(),
            gasLimit=values[7].decode(),
            maxFee=amount(values[8]),
        )
    elif name == "MsgExec":
        obj.update(
            grantee=values[1].decode(),
            msgs=[as_json(v) for k, v in fields(data) if k == 2],
        )
    elif name == "MsgGrant":
        grant = dict(fields(values[3]))
        obj.update(
            granter=values[1].decode(),
            grantee=values[2].decode(),
            grant=dict(authorization=as_json(grant[1])),
        )
    elif name == "GenericAuthorization":
        obj.update(msg=values[1].decode())
    elif name == "MsgRevoke":
        obj.update(
            granter=values[1].decode(),
            grantee=values[2].decode(),
            msgTypeUrl=values[3].decode(),
        )
    elif name == "AllowedMsgAllowance":
        obj.update(allowance=as_json(values[1]), allowedMessages=[values[2].decode()])
    elif name == "PeriodicAllowance":
        from import_grants import when

        obj.update(
            basic=dict(spendLimit=[amount(dict(fields(values[1]))[1])]),
            period="60s",
            periodSpendLimit=[amount(values[3])],
            periodCanSpend=[amount(values[4])],
            periodReset=when(dict(fields(values[5]))[1]),
        )
    elif name == "BasicAllowance":
        obj.update(spendLimit=[amount(values[1])])
    else:
        obj["delegatorAddress"] = values[1].decode()
        if name == "MsgSetWithdrawAddress":
            obj.update(withdraw_address=values[2].decode())
        elif name == "MsgBeginRedelegate":
            obj.update(
                validatorSrcAddress=values[2].decode(),
                validator_dst_address=values[3].decode(),
                amount=amount(values[4]),
            )
        else:
            obj.update(validator_address=values[2].decode())
            if 3 in values:
                obj["amount"] = amount(values[3])
            if 4 in values:
                obj["creationHeight"] = str(values[4])
    if "gov.v1beta1" in url:
        obj.pop("metadata", None)
        for option in obj.get("options", []):
            option["weight"] = str(int(option["weight"]) / 10**18)
    return obj


def warp_setup(owner, key):
    from signed_warp import setup_warp, identifier

    def call(name, data, who=owner):
        return any_msg(
            b"/hyperlane." + name + b".v1.Msg" + data[0], msg(1, who) + data[1]
        )

    return setup_warp(owner, [key], identifier, call)


def run(net, mode, as_text=False):
    # Recorded replies need the same key on every run.
    key = Ed25519PrivateKey.from_private_bytes(bytes([7]) * 32)

    validators = []
    promises = {}
    json_items = {}
    owners = []

    def configure(g, a, b):
        validators.extend(
            t["body"]["messages"][0]["validator_address"].encode()
            for t in g["genutil"]["gen_txs"]
        )
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        if as_text:
            g["ibc"]["channel_genesis"]["channels"][-1]["version"] = version(
                b, "proto3json"
            ).decode()
        state = g["interchainaccounts"]["host_genesis_state"]
        state["interchain_accounts"] = [
            {
                "connection_id": "connection-0",
                "port_id": "icacontroller-owner",
                "account_address": b.decode(),
            }
        ]
        if mode == "evidence":
            from submit_evidence import configure as evidence_store

            evidence_store(g, a, b)
        if mode == "circuit":
            g["circuit"]["account_permissions"] = [
                dict(address=b.decode(), permissions=dict(level="LEVEL_SUPER_ADMIN"))
            ]
        if mode == "promise":
            from cryptography.hazmat.primitives.asymmetric import ec
            from hashlib import sha256
            from genesis_promises import cases
            from signed_check import address, bech32

            owner = ec.generate_private_key(ec.SECP256K1())
            owners.append(address(owner))
            holder = bech32(sha256(b"fibre").digest()[:20])
            funds = dict(denom="utia", amount="1500000")
            g["bank"]["balances"].append(dict(address=holder.decode(), coins=[funds]))
            supply = next(c for c in g["bank"]["supply"] if c["denom"] == "utia")
            supply["amount"] = str(int(supply["amount"]) + 1500000)
            g["fibre"]["escrow_accounts"] = [
                dict(signer=owners[0].decode(), balance=funds, available_balance=funds)
            ]
            for name, txs, _ in cases(b, a, None, owner) + cases(b, a, None):
                if name in (
                    "pending",
                    "timeout payout",
                    "funded",
                    "foreign",
                    "signed",
                    "short promise",
                ):
                    item, raw = txs[0][-1]
                    promises[name] = raw
                    json_items[raw] = item
        if mode in ("vote", "weighted", "proposal"):
            g["gov"]["params"]["min_deposit"][0]["amount"] = "10000"
        if mode in ("exec", "nested"):
            g["authz"]["authorization"] = [
                dict(
                    granter=a.decode(),
                    grantee=b.decode(),
                    authorization={
                        "@type": "/cosmos.bank.v1beta1.SendAuthorization",
                        "spend_limit": [dict(denom="utia", amount="1000")],
                    },
                )
            ]
        if mode in (
            "legacy",
            "evidence",
            "blob",
            "authority",
            "ibc_admin",
            "controller",
            "circuit",
            "promise",
            "wildcard",
            "multi",
            "utf8",
            "weighted",
            "proposal",
            "authz",
            "expiration",
            "periodic",
            "exec",
            "nested",
            "validator",
            "celestia",
            "warp",
            "vesting",
        ):
            state["params"]["allow_messages"] = ["*"]

    def scenario(a, b, keys, tx, legacy):
        def packet(*items):
            raw = b"".join(msg(1, item) for item in items)
            if as_text:
                raw = json.dumps(
                    {
                        "messages": [
                            json_items[item] if item in json_items else as_json(item)
                            for item in items
                        ]
                    }
                ).encode()
            return b'{"type":1,"data":"' + b64encode(raw) + b'"}'

        pay = send(b, a, 55)
        over = send(b, a, 2_000_000)
        other = send(a, b, 23)
        community = any_msg(
            b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
            msg(1, coin(20)) + msg(2, b),
        )
        packets = [
            packet(pay),
            packet(other),
            packet(pay, other),
            packet(pay, over),
            packet(pay, pay),
            packet(community),
            packet(pay, community),
            packet(community, over),
            packet(send(b, b"bad", 2)),
            packet(send(b, a, 0)),
            packet(send(b, a, -3)),
            packet(pay),
        ]
        if mode == "promise":
            funded = promises["funded"]
            timeout = promises["timeout payout"]
            packets = [
                packet(promises[k])
                for k in ("pending", "signed", "short promise", "foreign")
            ] + [
                packet(funded, over),
                packet(funded, funded),
                packet(funded),
                packet(funded),
                packet(timeout, over),
                packet(timeout),
                packet(timeout),
            ]
        if mode == "circuit":
            target = b"/cosmos.bank.v1beta1.MsgSend"
            names = b"/cosmos.circuit.v1.Msg"
            grant = any_msg(
                names + b"AuthorizeCircuitBreaker",
                msg(1, b) + msg(2, a) + msg(3, num(1, 1) + msg(2, target)),
            )

            def change(trip, who=b):
                name = b"Trip" if trip else b"Reset"
                return any_msg(
                    names + name + b"CircuitBreaker",
                    msg(1, who) + msg(2 if trip else 3, target),
                )

            trip = change(True)
            reset = change(False)
            packets = [
                packet(change(True, a)),
                packet(grant, over),
                packet(grant),
                packet(reset),
                packet(trip, pay),
                packet(pay),
                packet(trip),
                packet(pay),
                packet(trip),
                packet(reset, over),
                packet(pay),
                packet(reset, pay),
                packet(pay),
            ]
        if mode == "blob":
            from genesis_blobs import cases

            def payment(case):
                item, raw = case
                json_items[raw] = item
                return raw

            opts = {
                k: payment(data[0][-1])
                for k, data, _ in cases(b, a, None)
                if k in ("pay", "zero", "v1", "v2", "reserved", "short")
            }
            packets = [packet(p) for p in opts.values()] + [
                packet(pay, opts["short"]),
                packet(opts["pay"], over),
                packet(opts["pay"], opts["v1"]),
                packet(pay),
            ]
        if mode == "legacy":
            from signed_legacy import CONTENTS

            def legacy_item(kind, direct=False, title=b"Title"):
                content = any_msg(b"/" + kind, msg(1, title) + msg(2, b"Summary"))
                if direct:
                    url = b"/cosmos.gov.v1.MsgExecLegacyContent"
                    body = msg(1, content) + msg(2, b)
                    data = dict(authority=b.decode())
                else:
                    url = b"/cosmos.gov.v1beta1.MsgSubmitProposal"
                    body = msg(1, content) + msg(2, coin(10000)) + msg(3, b)
                    data = dict(
                        proposer=b.decode(),
                        initial_deposit=[dict(denom="utia", amount="10000")],
                    )
                raw = any_msg(url, body)
                data["@type"] = url.decode()
                data["content"] = {
                    "@type": "/" + kind.decode(),
                    "title": title.decode(),
                    "description": "Summary",
                }
                json_items[raw] = data
                return raw

            packets = [
                packet(legacy_item(k, direct))
                for direct in (False, True)
                for k in (CONTENTS if direct else [CONTENTS[0], CONTENTS[3]])
            ] + [
                packet(legacy_item(CONTENTS[0], title=b" ")),
                packet(pay, legacy_item(CONTENTS[0])),
                packet(pay),
            ]
        if mode == "evidence":
            from submit_evidence import EQUIV, SUBMIT, record

            def evidence(data):
                body = msg(1, b)
                item = {"@type": SUBMIT.decode(), "submitter": b.decode()}
                if data is not None:
                    body += msg(2, any_msg(EQUIV, data))
                    f = dict(fields(data))
                    item["evidence"] = {
                        "@type": EQUIV.decode(),
                        "height": str(f[1]),
                        "time": "2024-02-29T00:00:00.123456789Z"
                        if f[2]
                        else "1970-01-01T00:00:00Z",
                        "power": str(f[3]),
                        "consensus_address": f[4].decode(),
                    }
                raw = any_msg(SUBMIT, body)
                json_items[raw] = item
                return raw

            packets = [
                packet(evidence(e))
                for e in (
                    None,
                    record(time=b""),
                    record(height=0),
                    record(power=0),
                    record(cons=b""),
                    record(),
                )
            ] + [
                packet(pay, evidence(None)),
                packet(pay),
                packet(pay, evidence(record(height=2))),
            ]
        if mode == "controller":
            base = b"/ibc.applications.interchain_accounts.controller.v1.Msg"

            def controller(name, who=b, connection=b"connection-0"):
                url = base + name
                fields_json = {"@type": url.decode()}
                body = msg(1, who)
                if name == b"UpdateParams":
                    fields_json["signer"] = who.decode()
                else:
                    fields_json.update(
                        owner=who.decode(), connection_id=connection.decode()
                    )
                    body += msg(2, connection)
                if name == b"SendTx":
                    body += msg(3, num(1, 1) + msg(2, b"test")) + num(4, 5)
                    fields_json.update(
                        packet_data={"type": "TYPE_EXECUTE_TX", "data": "dGVzdA=="},
                        relative_timeout="5",
                    )
                action = any_msg(url, body)
                json_items[action] = fields_json
                return action

            register = b"RegisterInterchainAccount"
            warp_url = b"/hyperlane.warp.v1.MsgSetTokenResponse"
            warp = any_msg(warp_url, b"")
            json_items[warp] = {"@type": warp_url.decode()}

            def execute(action):
                url = b"/cosmos.authz.v1beta1.MsgExec"
                raw = any_msg(url, msg(1, b) + msg(2, action))
                json_items[raw] = {
                    "@type": url.decode(),
                    "grantee": b.decode(),
                    "msgs": [json_items[action]],
                }
                return raw

            packets = [
                packet(controller(register, connection=b"bad")),
                packet(controller(register, who=a)),
                packet(pay, controller(register)),
                packet(controller(b"SendTx")),
                packet(controller(b"UpdateParams")),
                packet(warp),
                packet(pay, execute(controller(register))),
                packet(execute(controller(register, who=a))),
                packet(execute(warp)),
                packet(pay),
            ]
        if mode == "authority":
            urls = [
                "cosmos.upgrade.v1beta1.MsgSoftwareUpgrade",
                "cosmos.upgrade.v1beta1.MsgCancelUpgrade",
                "cosmos.gov.v1.MsgUpdateParams",
                "cosmos.staking.v1beta1.MsgUpdateParams",
                "cosmos.consensus.v1.MsgUpdateParams",
                "cosmos.bank.v1beta1.MsgSetSendEnabled",
                "cosmos.bank.v1beta1.MsgUpdateParams",
                "cosmos.auth.v1beta1.MsgUpdateParams",
                "cosmos.distribution.v1beta1.MsgUpdateParams",
                "cosmos.slashing.v1beta1.MsgUpdateParams",
                "celestia.minfee.v1.MsgUpdateMinfeeParams",
                "celestia.blob.v1.MsgUpdateBlobParams",
            ]
            if not legacy:
                urls.append("celestia.fibre.v1.MsgUpdateFibreParams")
            privileged = [any_msg(b"/" + u.encode(), msg(1, b)) for u in urls]
            spend = any_msg(
                b"/cosmos.distribution.v1beta1.MsgCommunityPoolSpend",
                msg(1, b) + msg(2, a) + msg(3, coin(500)),
            )
            packets = [packet(p) for p in privileged] + [
                packet(pay, spend),
                packet(spend),
                packet(pay),
            ]
        if mode == "ibc_admin":
            namespaces = [
                "core.client",
                "core.channel",
                "core.connection",
                "applications.transfer",
                "applications.interchain_accounts.host",
            ]
            privileged = [
                any_msg(b"/ibc." + n.encode() + b".v1.MsgUpdateParams", msg(1, b))
                for n in namespaces
            ]

            def recover(other):
                return any_msg(
                    b"/ibc.core.client.v1.MsgRecoverClient",
                    msg(1, b"07-tendermint-0") + msg(2, other) + msg(3, b),
                )

            privileged.extend(
                [
                    recover(b"07-tendermint-0"),
                    recover(b"07-tendermint-1"),
                    any_msg(b"/ibc.core.channel.v1.MsgChannelUpgradeInit", msg(4, b)),
                    any_msg(b"/ibc.core.client.v1.MsgIBCSoftwareUpgrade", msg(3, b)),
                ]
            )
            packets = [packet(p) for p in privileged] + [
                packet(pay, privileged[2]),
                packet(pay),
            ]
        if mode == "utf8":
            from safe_queries import request

            bad = b"\xff"
            route = b"/cosmos.bank.v1beta1.Query/Params"
            cases = [
                transfer(b, **{field: bad})
                for field in ("port", "chan", "recipient", "memo", "denom")
            ]
            cases.extend(
                [
                    transfer(bad),
                    request(bad, (route, b"")),
                    request(b, (bad, b"")),
                    any_msg(
                        b"/ibc.applications.interchain_accounts.controller.v1.MsgRegisterInterchainAccount",
                        msg(1, b) + msg(2, bad),
                    ),
                    any_msg(
                        b"/ibc.core.channel.v1.MsgChannelOpenInit",
                        msg(1, b"transfer") + msg(2, msg(3, msg(1, bad))) + msg(3, b),
                    ),
                    any_msg(
                        b"/ibc.core.client.v1.MsgRecoverClient", msg(1, bad) + msg(3, b)
                    ),
                    any_msg(b"/celestia.signal.v1.MsgTryUpgrade", msg(1, bad)),
                    any_msg(b"/cosmos.gov.v1beta1.MsgVote", num(1, 1) + msg(2, bad)),
                    any_msg(b"/hyperlane.warp.v1.MsgRemoteTransfer", msg(1, bad)),
                    request(b, (route, b""), (bad, b"")),
                ]
            )
            packets = [packet(case) for case in cases] + [
                packet(pay, cases[-1]),
                packet(pay),
            ]
        if mode == "batch":
            zero = send(b, a, 0)
            packets = [
                packet(pay, zero),
                packet(over, zero),
                packet(zero, pay),
                packet(pay, pay, zero),
                packet(community, zero),
                packet(pay),
            ]
        if mode == "wildcard":
            packets.insert(0, packet(b""))
        if mode == "allowance":
            parties = msg(1, b) + msg(2, a)
            grant = pack(
                b"MsgGrantAllowance",
                parties + msg(3, pack(b"BasicAllowance", msg(1, coin(1000)))),
            )
            revoke = pack(b"MsgRevokeAllowance", parties)
            packets = [
                packet(revoke),
                packet(grant, over),
                packet(grant),
                packet(revoke, over),
                packet(revoke),
                packet(grant, revoke),
                packet(revoke),
            ]
        if mode == "vesting":
            from cryptography.hazmat.primitives.asymmetric import ec
            from signed_check import address

            recipients = [
                address(ec.generate_private_key(ec.SECP256K1())) for _ in range(2)
            ]

            def vest(to, who=b, start=1791955700, delayed=False):
                return any_msg(
                    b"/cosmos.vesting.v1beta1.MsgCreateVestingAccount",
                    msg(1, who)
                    + msg(2, to)
                    + msg(3, coin(11000))
                    + num(4, 1793048800)
                    + (num(5, 1) if delayed else b"")
                    + num(6, start),
                )

            az = b"/cosmos.authz.v1beta1.MsgPruneExpiredGrants"
            fg = b"/cosmos.feegrant.v1beta1.MsgPruneAllowances"
            first, second = recipients
            packets = [
                packet(vest(first, who=a)),
                packet(vest(first, start=1793048801)),
                packet(vest(first), over),
                packet(vest(first)),
                packet(vest(first)),
                packet(vest(a)),
                packet(vest(second, delayed=True)),
                packet(any_msg(az, msg(1, a))),
                packet(any_msg(az, msg(1, b))),
                packet(any_msg(fg, msg(1, b)), over),
                packet(any_msg(fg, msg(1, b))),
            ]
        if mode in ("validator", "celestia"):
            from signed_registration import register
            from edit_gas import edit

            pub = Ed25519PrivateKey.generate().public_key().public_bytes_raw()
            from signed_rewards import operator

            create = register(b, pub, amount=b"10000")
            op = operator(b)
            reward = any_msg(
                b"/cosmos.distribution.v1beta1.MsgDepositValidatorRewardsPool",
                msg(1, b) + msg(2, op) + msg(3, coin(30000)),
            )
            commission = any_msg(
                b"/cosmos.distribution.v1beta1.MsgWithdrawValidatorCommission",
                msg(1, op),
            )
            unjail = any_msg(b"/cosmos.slashing.v1beta1.MsgUnjail", msg(1, op))
            packets = [
                packet(edit(b)),
                packet(register(a, pub)),
                packet(create, over),
                packet(create),
                packet(create),
                packet(edit(b)),
                packet(edit(b, msg(3, b"110000000000000000"))),
                packet(edit(a)),
                packet(edit(b, name=b"rolled back"), over),
                packet(edit(b, name=b"keeper")),
                packet(unjail),
                packet(commission),
                packet(reward, over),
                packet(reward),
                packet(commission, over),
                packet(commission),
                packet(commission),
            ]
            if mode == "celestia":
                signal = any_msg(
                    b"/celestia.signal.v1.MsgSignalVersion", msg(1, op) + num(2, 11)
                )
                attempt = any_msg(b"/celestia.signal.v1.MsgTryUpgrade", msg(1, b))
                packets = [
                    packet(signal),
                    packet(create, signal, over),
                    packet(create),
                    packet(signal, over),
                    packet(signal),
                    packet(attempt),
                ]
                if not legacy:
                    provider = any_msg(
                        b"/celestia.valaddr.v1.MsgSetFibreProviderInfo",
                        msg(1, op) + msg(2, b"node.example.org:9090"),
                    )
                    deposit = any_msg(
                        b"/celestia.fibre.v1.MsgDepositToEscrow",
                        msg(1, b) + msg(2, coin(50000)),
                    )
                    withdraw = any_msg(
                        b"/celestia.fibre.v1.MsgRequestWithdrawal",
                        msg(1, b) + msg(2, coin(30000)),
                    )
                    packets.extend(
                        [
                            packet(provider, over),
                            packet(provider),
                            packet(deposit, over),
                            packet(withdraw),
                            packet(deposit),
                            packet(withdraw, over),
                            packet(withdraw),
                            packet(withdraw),
                            packet(deposit, withdraw),
                        ]
                    )
        if mode == "warp":
            from signed_warp import identifier, deliver

            actions, create, enroll, raw, mailbox, warp = warp_setup(b, keys[1])
            process = deliver(b, mailbox, raw)
            token = identifier(b"router_app", 2)
            burn = warp(
                b"RemoteTransfer",
                num(3, 6)
                + msg(4, b"0x" + raw[9:41].hex().encode())
                + msg(5, b"75")
                + msg(6, identifier(b"router_post_dispatch"))
                + msg(7, b"1000")
                + msg(8, coin(1)),
            )
            packets = [
                packet(actions[0], over),
                packet(*actions[:2]),
                packet(actions[2], over),
                packet(actions[2]),
                packet(*actions[3:]),
                packet(create, over),
                packet(create),
                packet(enroll),
                packet(deliver(a, mailbox, raw)),
                packet(process, over),
                packet(process),
                packet(process),
                packet(burn, over),
                packet(burn),
                packet(burn),
            ]
        if mode in ("exec", "nested"):

            def act(*items, grantee=b):
                return any_msg(
                    b"/cosmos.authz.v1beta1.MsgExec",
                    msg(1, grantee) + b"".join(msg(2, item) for item in items),
                )

            packets = [
                packet(act(other, pay)),
                packet(act(send(a, b, 200)), over),
                packet(act(send(a, b, 1001))),
                packet(act(send(a, b, 900), send(a, b, 78))),
                packet(act(send(a, b, 977)), over),
                packet(act(send(a, b, 977))),
                packet(act(other)),
                packet(act(pay, grantee=a)),
                packet(act()),
                packet(act(pay)),
            ]
            if mode == "nested":
                packets = [
                    packet(act(act(other, pay))),
                    packet(act(act(pay, grantee=a))),
                    packet(act(act(other), act(send(a, b, 955)))),
                    packet(act(act(send(a, b, 977))), over),
                    packet(act(act(act(send(a, b, 977))))),
                    packet(act(act(other))),
                    packet(act(act())),
                    packet(act(pay, act(pay), act(act(pay)))),
                ]
        if mode in ("authz", "expiration"):
            pair = msg(1, b) + msg(2, a)
            prefix = b"/cosmos.authz.v1beta1."
            route = b"/cosmos.bank.v1beta1.MsgSend"
            generic = any_msg(prefix + b"GenericAuthorization", msg(1, route))
            grant = any_msg(prefix + b"MsgGrant", pair + msg(3, msg(1, generic)))
            revoke = any_msg(prefix + b"MsgRevoke", pair + msg(3, route))
            packets = [
                packet(revoke),
                packet(grant, over),
                packet(revoke),
                packet(grant),
                packet(revoke, over),
                packet(revoke),
                packet(grant, revoke),
            ]
            if mode == "expiration":

                def dated(stamp, empty_coin=False):
                    action = as_json(grant)
                    action["grant"]["expiration"] = stamp
                    if empty_coin:
                        action["grant"]["authorization"] = {
                            "@type": "/cosmos.bank.v1beta1.SendAuthorization",
                            "spend_limit": [None],
                        }
                    raw = json.dumps(dict(messages=[action])).encode()
                    return b'{"type":1,"data":"' + b64encode(raw) + b'"}'

                packets = [
                    dated("2099-01-01T1:00:00,5+24:60"),
                    packet(revoke),
                    dated("2099-01-01T00:00:00.123456789012-07:30"),
                    packet(revoke),
                    dated("2099-02-29T00:00:00Z"),
                    dated("2099-01-01T00:00:00+25:00"),
                    dated("2099-01-01T1:00:00,5+24:60", True),
                    dated(None),
                    packet(revoke),
                ]
        if mode == "periodic":
            pair = msg(1, b) + msg(2, a)
            basic = msg(1, coin(20000))
            periodic = pack(
                b"PeriodicAllowance",
                msg(1, basic)
                + msg(2, num(1, 60))
                + msg(3, coin(10000))
                + msg(4, coin(10000))
                + msg(5, num(1, 1792048800)),
            )
            nested = pack(
                b"AllowedMsgAllowance",
                msg(1, periodic) + msg(2, b"/cosmos.bank.v1beta1.MsgSend"),
            )
            grant = pack(b"MsgGrantAllowance", pair + msg(3, periodic))
            wrapped = pack(b"MsgGrantAllowance", pair + msg(3, nested))
            revoke = pack(b"MsgRevokeAllowance", pair)
            packets = [
                packet(grant, over),
                packet(grant),
                packet(wrapped),
                packet(revoke),
                packet(wrapped),
                packet(revoke, over),
                packet(revoke),
            ]
        if mode == "stake":
            staking = b"/cosmos.staking.v1beta1.Msg"
            distr = b"/cosmos.distribution.v1beta1.Msg"
            base = msg(1, b) + msg(2, validators[0])
            delegate = any_msg(staking + b"Delegate", base + msg(3, coin(350000)))
            withdraw = any_msg(distr + b"WithdrawDelegatorReward", base)
            address = any_msg(distr + b"SetWithdrawAddress", msg(1, b) + msg(2, a))
            unbond = any_msg(staking + b"Undelegate", base + msg(3, coin(20000)))
            cancel = any_msg(
                staking + b"CancelUnbondingDelegation",
                base + msg(3, coin(10000)) + num(4, 7),
            )
            move = any_msg(
                staking + b"BeginRedelegate",
                base + msg(3, validators[-1]) + msg(4, coin(20000)),
            )
            packets = [
                packet(delegate),
                packet(address, over),
                packet(address),
                packet(withdraw),
                packet(unbond, over),
                packet(unbond),
                packet(cancel, over),
                packet(cancel),
                packet(move, over),
                packet(move),
                packet(withdraw),
            ]
        if mode == "multi":

            def row(i, addr, n):
                return msg(i, msg(1, addr) + msg(2, coin(n)))

            def multi(*inputs):
                return any_msg(
                    b"/cosmos.bank.v1beta1.MsgMultiSend",
                    b"".join(row(1, addr, 20) for addr in inputs)
                    + row(2, a, 10)
                    + row(2, b, 10),
                )

            packets = [
                packet(multi(a)),
                packet(multi(b, a)),
                packet(multi(b, b)),
                packet(multi(b), over),
                packet(multi(b)),
                packet(multi()),
            ]
        start = []
        if mode == "transfer":
            move = transfer(b, memo=b"hello")
            packets = [
                packet(move),
                packet(move, over),
                packet(transfer(a)),
                packet(transfer(b, chan=b"channel-9")),
                packet(transfer(b, amount=b"0")),
                packet(transfer(b, recipient=b" ")),
                packet(pay, transfer(b, amount=b"0")),
                packet(move, move),
            ]
        if mode in ("vote", "weighted", "proposal"):
            from hashlib import sha256

            from signed_check import bech32

            gov = bech32(sha256(b"gov").digest()[:20])
            proposal = any_msg(
                b"/cosmos.gov.v1.MsgSubmitProposal",
                msg(1, send(gov, b, 1))
                + msg(2, coin(10000))
                + msg(3, a)
                + msg(4, b"metadata")
                + msg(5, b"title")
                + msg(6, b"summary"),
            )
            start = [tx(0, 0, proposal)]

            def vote(opt, who=b, id=1):
                return any_msg(
                    b"/cosmos.gov.v1.MsgVote",
                    num(1, id) + msg(2, who) + num(3, opt) + msg(4, b"metadata"),
                )

            packets = [
                packet(vote(1)),
                packet(vote(2), over),
                packet(vote(3)),
                packet(vote(4)),
                packet(vote(1, a)),
                packet(vote(1, id=2)),
                packet(vote(0)),
                packet(vote(2)),
            ]
            if mode == "proposal":
                start = []
                old = b"/cosmos.gov.v1beta1.Msg"
                base = num(1, 1) + msg(2, b)
                submit = any_msg(
                    b"/cosmos.gov.v1.MsgSubmitProposal",
                    msg(1, send(gov, b, 1))
                    + msg(2, coin(10000))
                    + msg(3, b)
                    + msg(4, b"metadata")
                    + msg(5, b"title")
                    + msg(6, b"summary"),
                )
                cancel = any_msg(b"/cosmos.gov.v1.MsgCancelProposal", base)
                deposit = any_msg(old + b"Deposit", base + msg(3, coin(1000)))
                simple = any_msg(old + b"Vote", base + num(3, 1))
                split = any_msg(
                    old + b"VoteWeighted",
                    base
                    + b"".join(
                        msg(3, num(1, n) + msg(2, b"500000000000000000"))
                        for n in (1, 2)
                    ),
                )
                packets = [
                    packet(proposal),
                    packet(submit, over),
                    packet(submit),
                    packet(deposit, over),
                    packet(deposit),
                    packet(simple),
                    packet(split, over),
                    packet(split),
                    packet(cancel, over),
                    packet(cancel),
                    packet(simple),
                    packet(cancel),
                    packet(submit),
                ]
            if mode == "weighted":

                def weighted(*pairs, who=b):
                    items = b"".join(
                        msg(3, num(1, opt) + msg(2, w)) for opt, w in pairs
                    )
                    return any_msg(
                        b"/cosmos.gov.v1.MsgVoteWeighted",
                        num(1, 1) + msg(2, who) + items + msg(4, b"weights"),
                    )

                def deposit(id=1):
                    return any_msg(
                        b"/cosmos.gov.v1.MsgDeposit",
                        num(1, id) + msg(2, b) + msg(3, coin(1000)),
                    )

                split = weighted((1, b"0.75"), (2, b"0.25"))
                packets = [
                    packet(split),
                    packet(weighted((1, b"1.0")), over),
                    packet(weighted((1, b"0.50"), (1, b"0.50"))),
                    packet(weighted((2, b"0.25"))),
                    packet(weighted((1, b"1"), who=a)),
                    packet(deposit()),
                    packet(deposit(99)),
                    packet(deposit(), over),
                    packet(weighted((3, b"1.000000000000000000"))),
                ]
        cases = [start] + [
            [tx(0, i + len(start), receive(key, a, 8 + i, 1 + i, p))]
            for i, p in enumerate(packets)
        ]
        codes = [0] * (len(packets) + len(start))
        if mode == "evidence":
            # A recovered panic consumes the relayer nonce, but neither
            # the packet sequence nor the solo-machine proof sequence.
            codes[-1] = 111222
            i = len(packets) - 1
            cases.append(
                [tx(0, len(codes), receive(key, a, 8 + i, 1 + i, packet(pay)))]
            )
            codes.append(0)
        return (
            cases,
            codes,
            lambda h: (
                [
                    msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
                    for name in (b"NextSequenceReceive", b"PacketAcknowledgements")
                ]
                + (
                    [
                        msg(
                            6,
                            msg(1, msg(1, b if mode in ("exec", "nested") else a))
                            + msg(2, b"/cosmos.authz.v1beta1.Query/GranteeGrants"),
                        )
                    ]
                    if mode in ("authz", "exec", "nested", "expiration")
                    else []
                )
                + (
                    [
                        msg(
                            6,
                            msg(1, msg(1, a))
                            + msg(2, b"/cosmos.feegrant.v1beta1.Query/Allowances"),
                        )
                    ]
                    if mode == "periodic"
                    else []
                )
                + (
                    [
                        msg(
                            6,
                            msg(1, msg(1, op))
                            + msg(2, b"/cosmos.staking.v1beta1.Query/Validator"),
                        )
                    ]
                    if mode in ("validator", "celestia")
                    else []
                )
                + (
                    [
                        msg(
                            6,
                            msg(1, num(1, 11))
                            + msg(2, b"/celestia.signal.v1.Query/VersionTally"),
                        )
                    ]
                    if mode == "celestia"
                    else []
                )
                + (
                    [
                        msg(
                            6, msg(1, msg(1, owners[0] if owners else b)) + msg(2, path)
                        )
                        for path in (
                            b"/celestia.fibre.v1.Query/EscrowAccount",
                            b"/celestia.fibre.v1.Query/Withdrawals",
                        )
                    ]
                    + [
                        msg(
                            6,
                            msg(
                                2, b"/celestia.valaddr.v1.Query/AllBondedFibreProviders"
                            ),
                        )
                    ]
                    if mode in ("celestia", "promise") and not legacy
                    else []
                )
                + (
                    [
                        msg(
                            6,
                            msg(1, msg(1, to))
                            + msg(2, b"/cosmos.auth.v1beta1.Query/Account"),
                        )
                        for to in recipients
                    ]
                    if mode == "vesting"
                    else []
                )
                + (
                    [
                        msg(
                            6,
                            msg(1, msg(1, token))
                            + msg(2, b"/hyperlane.warp.v1.Query/" + method),
                        )
                        for method in (b"Token", b"BridgedSupply", b"RemoteRouters")
                    ]
                    if mode == "warp"
                    else []
                )
                + (
                    [
                        msg(6, msg(2, b"/cosmos.circuit.v1.Query/DisabledList")),
                        msg(
                            6,
                            msg(1, msg(1, a))
                            + msg(2, b"/cosmos.circuit.v1.Query/Account"),
                        ),
                    ]
                    if mode == "circuit"
                    else []
                )
            ),
        )

    if mode == "controller":
        # Go refuses MsgSetTokenResponse with code 1, not code 7 as celestia-rs.
        name = f"ica-controller-{'json' if as_text else 'proto'}"
        return compare(net, scenario, configure, recorded=name)
    records = compare(net, scenario, configure)
    successes = {
        "blob": [0, 1, 2, 8, 9],
        "legacy": [10],
        "evidence": [7, 8],
        "authority": [15 if net == "empty" else 14],
        "ibc_admin": [10],
        "promise": [6, 9],
        "circuit": [2, 5, 6, 11, 12],
        "celestia": [2, 4, 5] + ([7, 10, 12, 14] if net == "empty" else []),
        "warp": [1, 3, 4, 6, 7, 10, 13],
        "proposal": [2, 4, 5, 7, 9, 12],
        "vesting": [3, 6, 8, 10],
        "validator": [3, 5, 9, 13, 15],
        "exec": [0, 5, 9],
        "nested": [0, 4, 7],
        "weighted": [0, 5, 8],
        "expiration": [0, 1, 2, 3, 7, 8],
        "authz": [3, 5, 6],
        "periodic": [1, 3, 4, 6],
    }
    if mode in successes:
        acks = [
            json.loads(dict(fields(attr))[2])
            for q, r, _ in records
            if next(fields(q))[0] == 20
            for tag, result in fields(next(fields(r))[1])
            if tag == 2
            for k, event in fields(result)
            if k == 7 and b"write_acknowledgement" in event
            for field, attr in fields(event)
            if field == 2 and dict(fields(attr))[1] == b"packet_ack"
        ]
        assert [i for i, ack in enumerate(acks) if "result" in ack] == successes[
            mode
        ], acks


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        if net == "empty":
            for as_text in (False, True):
                run(net, "promise", as_text)
        run(net, "utf8")
        run(net, "expiration", True)
        for mode in (
            "normal",
            "legacy",
            "evidence",
            "blob",
            "authority",
            "ibc_admin",
            "controller",
            "circuit",
            "batch",
            "wildcard",
            "allowance",
            "periodic",
            "authz",
            "exec",
            "nested",
            "validator",
            "celestia",
            "warp",
            "vesting",
            "stake",
            "multi",
            "transfer",
            "vote",
            "weighted",
            "proposal",
        ):
            for as_text in (False, True):
                run(net, mode, as_text)
