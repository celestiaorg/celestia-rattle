"""Signed packet proofs delivered after IBC import and before transfer genesis."""

from functools import partial
from hashlib import sha256

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from genesis_channels import config
from genesis_transfers import run
from protocol import fields, msg, num
from signed_check import bech32
from signed_forwarding import data, encoded, settlement, setup
from signed_spend import any_msg

NOW = 1750000000000000000


def receive(a, key):
    payload = data(a, a)
    t = 1900000000000000000
    packet = (
        num(1, 10)
        + msg(2, b"transfer")
        + msg(3, b"channel-8")
        + msg(4, b"transfer")
        + msg(5, b"channel-0")
        + msg(6, payload)
        + msg(7)
        + num(8, t)
    )
    path = b"commitments/ports/transfer/channels/channel-8/sequences/10"
    digest = sha256(t.to_bytes(8) + bytes(16) + sha256(payload).digest()).digest()
    doc = (
        num(1, 1) + num(2, NOW + 1) + msg(3, b"tester") + msg(4, path) + msg(5, digest)
    )
    proof = msg(1, msg(1, num(1, 1) + msg(2, key.sign(doc)))) + num(2, NOW + 1)
    return any_msg(
        b"/ibc.core.channel.v1.MsgRecvPacket",
        msg(1, packet) + msg(2, proof) + msg(3, num(2, 1)) + msg(4, a),
    )


def gentx(wire):
    envelope = dict(fields(wire))
    url = envelope[1].decode()
    m = dict(fields(envelope[2]))
    p = dict(fields(m[1]))
    packet = {
        "sequence": str(p[1]),
        "source_port": p[2].decode(),
        "source_channel": p[3].decode(),
        "destination_port": p[4].decode(),
        "destination_channel": p[5].decode(),
        "data": encoded(p[6]),
        "timeout_height": {},
        "timeout_timestamp": str(p[8]),
    }
    item = {"@type": url, "packet": packet, "proof_height": {"revision_height": "1"}}
    if url.endswith("RecvPacket"):
        item.update(proof_commitment=encoded(m[2]), signer=m[4].decode())
    elif url.endswith("Acknowledgement"):
        item.update(
            acknowledgement=encoded(m[2]),
            proof_acked=encoded(m[3]),
            signer=m[5].decode(),
        )
    else:
        item.update(proof_unreceived=encoded(m[2]), next_sequence_recv="1")
        if url.endswith("TimeoutOnClose"):
            item.update(
                proof_close=encoded(m[3]),
                signer=m[6].decode(),
                counterparty_upgrade_sequence=str(m[7]),
            )
        else:
            item["signer"] = m[5].decode()
    return item, wire


def cases(key, connected, a, b, create):
    def send(**kwargs):
        return gentx(settlement(a, a, key, NOW, **kwargs))

    return [
        ("receive", [[create, gentx(receive(a, key))]], connected),
        (
            "ack",
            [[create, send(timeout=False, direct_ack=b'{"result":"AQ=="}')]],
            connected,
        ),
        ("refund", [[create, send(timeout=False)]], False),
        ("timeout", [[create, send(timeout=True)]], False),
        ("closed", [[create, send(timeout=True, on_close=True)]], False),
    ]


def connected(key, app, a):
    setup(app, a, a, key.public_key().public_bytes_raw(), NOW)


def funds(k, app, a):
    connected(k, app, a)
    bank = app["bank"]
    escrow = bech32(sha256(b"ics20-1\0transfer/channel-0").digest()[:20])
    bank["balances"].append(
        {"address": escrow.decode(), "coins": [{"denom": "utia", "amount": "50000"}]}
    )
    supply = next(c for c in bank["supply"] if c["denom"] == "utia")
    supply["amount"] = str(int(supply["amount"]) + 50000)
    app["transfer"]["total_escrowed"] = [{"denom": "utia", "amount": "50000"}]


if __name__ == "__main__":
    key = Ed25519PrivateKey.generate()
    for net in ("empty", "v9-empty"):
        for configure in (None, config, partial(connected, key), partial(funds, key)):
            run(net, partial(cases, key, configure not in (None, config)), configure)
