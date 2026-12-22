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

    if name == "MsgSend":
        obj.update(
            from_address=values[1].decode(),
            toAddress=values[2].decode(),
            amount=[amount(values[3])],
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
    return obj


def run(net, mode, as_text=False):
    key = Ed25519PrivateKey.generate()

    validators = []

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
        if mode in ("wildcard", "multi"):
            state["params"]["allow_messages"] = ["*"]

    def scenario(a, b, keys, tx, legacy):
        def packet(*items):
            raw = b"".join(msg(1, item) for item in items)
            if as_text:
                raw = json.dumps(
                    {"messages": [as_json(item) for item in items]}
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
        return (
            [
                [],
                *[
                    [tx(0, i, receive(key, a, 8 + i, 1 + i, p))]
                    for i, p in enumerate(packets)
                ],
            ],
            [0] * len(packets),
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
                for name in (b"NextSequenceReceive", b"PacketAcknowledgements")
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("normal", "wildcard", "allowance", "stake", "multi"):
            for as_text in (False, True):
                run(net, mode, as_text)
