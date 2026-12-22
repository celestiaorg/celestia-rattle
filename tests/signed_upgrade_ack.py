"""Authenticate channel upgrade acknowledgements with signed solo-machine proofs."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from protocol import fields, msg, num
from signed_scenario import compare, values
from signed_forwarding import setup
from signed_spend import any_msg
from sync_scenario import seed, reference, serve

NOW = 1750000000000000000
LOCAL = b"ports/icahost/channels/channel-2"
PEER = b"ports/icacontroller-owner/channels/channel-8"
HOST = msg(1, b"icahost") + msg(2, b"channel-2")
CONTROLLER = msg(1, b"icacontroller-owner") + msg(2, b"channel-8")


def channel(state, cp, hop, order=2, version=b"original", seq=35):
    return (
        num(1, state)
        + num(2, order)
        + msg(3, cp)
        + msg(4, hop)
        + msg(5, version)
        + num(6, seq)
    )


def upgrade(hop, version=b"v2", order=2, timeout=1900000000000000000):
    f = num(1, order) + msg(2, hop) + msg(3, version)
    return msg(1, f) + msg(2, msg(1) + num(2, timeout)) + num(3, 8)


def run(net, kind):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(
            g, a, b, key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw), NOW
        )
        cap = g["capability"]
        cap["index"] = "4"
        cap["owners"].append(
            dict(
                index="3",
                index_owners=dict(
                    owners=[
                        dict(module=m, name="capabilities/" + LOCAL.decode())
                        for m in ["ibc", "icahost"]
                    ]
                ),
            )
        )

    def proof(seq, path, data):
        time = NOW + seq
        doc = (
            num(1, seq) + num(2, time) + msg(3, b"tester") + msg(4, path) + msg(5, data)
        )
        return msg(1, msg(1, num(1, 1) + msg(2, key.sign(doc)))) + num(2, time)

    signed = []

    confirm = kind in ("auto", "confirm", "pending", "ordered", "unordered")
    opening = kind in ("reopen", "stale", "later", "finish")
    current = 1 if kind == "ordered" else 2
    proposed = 1 if kind == "unordered" else 2

    def scenario(a, b, keys, tx, legacy):
        state = (
            3
            if opening and kind != "finish"
            else 6
            if kind in ("auto", "pending", "finish", "ordered", "unordered")
            else 5
        )
        seq = 34 if kind == "stale" else 36 if kind == "later" else 35
        peer = channel(
            state,
            HOST,
            b"connection-4",
            proposed if state == 3 else current,
            b"v2" if state == 3 else b"original",
            seq,
        )
        other = upgrade(
            b"connection-7" if kind == "hop" else b"connection-4",
            b"v3" if kind == "version" else b"v2",
            1 if kind == "order" else proposed,
            NOW if kind == "expired" else 1900000000000000000,
        )
        channel_proof = proof(1, b"channelEnds/" + PEER, peer)
        upgrade_proof = proof(2, b"channelUpgrades/upgrades/" + PEER, other)
        if opening:
            action = b"Open"
            body = (
                HOST
                + num(3, state)
                + num(4, seq)
                + msg(5, channel_proof)
                + msg(6, num(2, 1))
                + msg(7, a)
            )
        elif confirm:
            action = b"Confirm"
            body = (
                HOST
                + num(3, state)
                + msg(4, other)
                + msg(5, channel_proof)
                + msg(6, upgrade_proof)
                + msg(7, num(2, 1))
                + msg(8, a)
            )
        else:
            action = b"Ack"
            body = (
                HOST
                + msg(3, other)
                + msg(4, channel_proof)
                + msg(5, upgrade_proof)
                + msg(6, num(2, 1))
                + msg(7, a)
            )
        signed.append(
            tx(0, 0, any_msg(b"/ibc.core.channel.v1.MsgChannelUpgrade" + action, body))
        )
        return [[], []], [], lambda h: []

    baseline = compare(net, scenario, configure)
    reqs = [q for q, _, _ in baseline]
    chain = dict(fields(next(fields(reqs[0]))[1]))[2]
    state = 3 if kind == "open" else 6 if kind == "complete" or opening else 5
    records = {
        b"channelEnds/" + LOCAL: channel(state, CONTROLLER, b"connection-0", current),
        b"nextSequenceSend/" + LOCAL: (8).to_bytes(8, "big"),
    }
    if kind != "missing":
        records[b"channelUpgrades/upgrades/" + LOCAL] = upgrade(
            b"connection-0", order=proposed
        )
    if opening:
        records[b"channelUpgrades/counterpartyUpgrade/" + LOCAL] = upgrade(
            b"connection-4"
        )
    if kind == "pending":
        records[b"commitments/" + LOCAL + b"/sequences/7"] = bytes(32)
    requests = seed(chain, reqs[:3], records, 9 if net.startswith("v9") else 10)
    requests.extend([msg(20, msg(1, signed[0]) + next(fields(reqs[3]))[1]), msg(11)])
    for name in [b"Channel", b"Upgrade", b"UpgradeError"]:
        requests.append(
            msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
        )
    expected = reference(chain, requests)
    actual = serve(chain, requests)

    def result(reply):
        return dict(fields(values(next(fields(reply))[1], 2)[0]))

    r = result(expected[2])
    got = result(actual[2])
    print(net, kind, "gas", r.get(6), got.get(6))
    assert r.get(1, 0) == {"missing": 30, "complete": 5, "stale": 29}.get(kind, 0)
    for i, (want, reply) in enumerate(zip(expected, actual, strict=True)):
        assert want == reply, (i, want[:70], reply[:70])


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in (
            "confirm",
            "auto",
            "pending",
            "ordered",
            "unordered",
            "reopen",
            "stale",
            "later",
            "finish",
            "open",
            "flushing",
            "expired",
            "order",
            "version",
            "hop",
            "missing",
            "complete",
        ):
            run(net, kind)
