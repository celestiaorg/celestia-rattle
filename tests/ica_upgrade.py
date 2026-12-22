"""Upgrade a live ICA host channel with consecutive signed solo-machine proofs."""

import json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg, num
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg
from signed_upgrade_ack import channel, upgrade, HOST, LOCAL, PEER, NOW


def version(addr, encoding):
    return json.dumps(
        dict(
            version="ics27-1",
            controller_connection_id="connection-4",
            host_connection_id="connection-0",
            address=addr.decode(),
            encoding=encoding,
            tx_type="sdk_multi_msg",
        ),
        separators=(",", ":"),
    ).encode()


def host(g, addr):
    cap = g["capability"]
    cap["index"] = "4"
    cap["owners"].append(
        dict(
            index="3",
            index_owners=dict(
                owners=[
                    dict(module=m, name="capabilities/" + LOCAL.decode())
                    for m in ("ibc", "icahost")
                ]
            ),
        )
    )
    ch = g["ibc"]["channel_genesis"]
    ch["next_channel_sequence"] = "3"
    ids = dict(port_id="icahost", channel_id="channel-2")
    ch["channels"].append(
        dict(
            ids,
            state="STATE_OPEN",
            ordering="ORDER_ORDERED",
            counterparty=dict(port_id="icacontroller-owner", channel_id="channel-8"),
            connection_hops=["connection-0"],
            version=version(addr, "proto3").decode(),
            upgrade_sequence="34",
        )
    )
    for kind in ("send", "recv", "ack"):
        ch[kind + "_sequences"].append(dict(ids, sequence="8"))


def actions(
    key,
    signer,
    addr,
    mode,
    bad=0,
    *,
    sequence=35,
    offset=0,
    reverse=False,
    offered=None,
    current=None,
    proof_time=NOW,
    remote=b"connection-4",
):
    def proof(seq, path, value):
        seq += offset
        time = proof_time + seq
        doc = (
            num(1, seq)
            + num(2, time)
            + msg(3, b"tester")
            + msg(4, path + PEER)
            + msg(5, value)
        )
        return msg(
            1, msg(1, num(1, 1) + msg(2, key.sign(doc + (b"." if seq == bad else b""))))
        ) + num(2, time)

    original = current or version(addr, "proto3")
    new = offered or version(addr, "proto3json")
    if reverse:
        original, new = new, original
    hop = b"connection-4"
    prefix = b"/ibc.core.channel.v1.MsgChannelUpgrade"
    fields = num(1, 2) + msg(2, remote) + msg(3, new)
    proposal = msg(1, fields) + msg(2, msg(1))

    def channel_proof(seq, state):
        return proof(
            seq,
            b"channelEnds/",
            channel(state, HOST, hop, version=original, seq=sequence),
        )

    def upgrade_proof(seq, value):
        return proof(seq, b"channelUpgrades/upgrades/", value)

    first = any_msg(
        prefix + b"Try",
        HOST
        + msg(3, b"connection-0")
        + msg(4, fields)
        + num(5, sequence)
        + msg(6, channel_proof(1, 3))
        + msg(7, upgrade_proof(2, proposal))
        + msg(8, num(2, 1))
        + msg(9, signer),
    )
    other = upgrade(hop, version=new)
    if mode == "ack":
        ack = any_msg(
            prefix + b"Ack",
            HOST
            + msg(3, other)
            + msg(4, channel_proof(3, 5))
            + msg(5, upgrade_proof(4, other))
            + msg(6, num(2, 1))
            + msg(7, signer),
        )
        return [first, ack]
    state = 6 if mode == "auto" else 5
    confirm = any_msg(
        prefix + b"Confirm",
        HOST
        + num(3, state)
        + msg(4, other)
        + msg(5, channel_proof(3, state))
        + msg(6, upgrade_proof(4, other))
        + msg(7, num(2, 1))
        + msg(8, signer),
    )
    if mode == "auto":
        return [first, confirm]
    finish = any_msg(
        prefix + b"Open",
        HOST
        + num(3, 6)
        + num(4, sequence)
        + msg(5, channel_proof(5, 6))
        + msg(6, num(2, 1))
        + msg(7, signer),
    )
    return [first, confirm, finish]


def run(net, mode):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)

    def scenario(a, b, keys, tx, legacy):
        items = actions(key, a, b, mode)
        return (
            [[], *[[tx(0, i, item)] for i, item in enumerate(items)]],
            [0] * len(items),
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
                for name in (b"Channel", b"Upgrade", b"UpgradeError")
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("open", "auto", "ack"):
            run(net, mode)
