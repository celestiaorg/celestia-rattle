"""Check JSON packet parsing, ordered receive sequence and error acknowledgements."""

from base64 import b64encode
from hashlib import sha256

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_upgrade import HOST, NOW, PEER, host, version
from protocol import msg, num
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg


def receive(key, a, n, seq, payload):
    deadline = 1900000000000000000
    packet = (
        num(1, n)
        + msg(2, b"icacontroller-owner")
        + msg(3, b"channel-8")
        + msg(4, b"icahost")
        + msg(5, b"channel-2")
        + msg(6, payload)
        + msg(7)
        + num(8, deadline)
    )
    path = b"commitments/" + PEER + b"/sequences/" + str(n).encode()
    digest = sha256(
        deadline.to_bytes(8) + bytes(16) + sha256(payload).digest()
    ).digest()
    doc = (
        num(1, seq)
        + num(2, NOW + seq)
        + msg(3, b"tester")
        + msg(4, path)
        + msg(5, digest)
    )
    proof = msg(1, msg(1, num(1, 1) + msg(2, key.sign(doc)))) + num(2, NOW + seq)
    return any_msg(
        b"/ibc.core.channel.v1.MsgRecvPacket",
        msg(1, packet) + msg(2, proof) + msg(3, num(2, 1)) + msg(4, a),
    )


def run(net, mode):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        state = g["interchainaccounts"]["host_genesis_state"]
        if mode != "missing":
            state["interchain_accounts"] = [
                {
                    "connection_id": "connection-0",
                    "port_id": "icacontroller-owner",
                    "account_address": b.decode(),
                }
            ]
        if mode in ("encoding", "metadata"):
            g["ibc"]["channel_genesis"]["channels"][-1]["version"] = (
                version(b, "unknown").decode() if mode == "encoding" else "{"
            )
        if mode == "disabled":
            state["params"]["host_enabled"] = False

    def scenario(a, b, keys, tx, legacy):
        payloads = [b'{"type":1,"data":""}']
        if mode == "parse":
            payloads.extend(
                [
                    b"bad",
                    b"[]",
                    b"null",
                    b"{}",
                    b'{"type":2}',
                    b'{"type":"TYPE_UNSPECIFIED"}',
                    b'{"type":"unknown"}',
                    b'{"type":"1"}',
                    b'{"type":1,"data":null}',
                    b'{"type":1,"data":[]}',
                    b'{"type":1,"data":[256]}',
                    b'{"type":1,"data":"!"}',
                    b'{"type":1,"memo":1}',
                    b'{"type":1,"extra":null}',
                    b'{"type":0,"type":1}',
                    b'{"type":1} trailing',
                    b'{"type":"TYPE_EXECUTE_TX"}',
                ]
            )
        if mode == "bytes":
            payloads.extend(
                [
                    b'{"type":1,"data":[16,null]}',
                    b'{"type":1,"data":[-1]}',
                    b'{"type":1,"data":[true]}',
                    b'{"type":1,"data":[16,1]}',
                    b'{"type":1,"data":"EAEl"}',
                    b'{"type":1,"data":"EAE="}',
                    b'{"type":1,"data":"EAF="}',
                    b'{"type":1,"data":"EAE"}',
                    rb'{"type":1,"data":"E\rA\nE="}',
                    rb'{"ty\u0070e":1,"data":[]}',
                    rb'{"type":"TYPE_EXECUTE_\u0054X"}',
                    b'{"type":2147483648}',
                    b'{"type":1,"data":42,"data":""}',
                    b'{"type":1,"memo":null}',
                ]
            )
        if mode in ("wire", "any"):
            send = b"/cosmos.bank.v1beta1.MsgSend"
            if mode == "wire":
                values = [
                    b"\0",
                    b"\x08",
                    b"\x08\0",
                    b"\x0a\xff",
                    b"\x0b\x0c",
                    b"\x0c",
                    b"\x0e",
                    b"\x16",
                    b"\xff" * 11,
                    msg(1, b"\x08"),
                    msg(1, b"\x10\0"),
                    msg(1, b"\x00"),
                    msg(1, b"\x0a\x01"),
                    b"\x13\x14",
                    b"\x13\x1c",
                    b"\x13\x1c\x14",
                    b"\x0a" + b"\xff" * 9 + b"\x01",
                ]
            else:
                values = [
                    msg(1, entry)
                    for entry in (
                        b"",
                        msg(1, b"/foo"),
                        msg(1, b"/cosmos.base.v1beta1.Coin"),
                        msg(1, b"/cosmos.bank.v1beta1.MsgSendResponse"),
                        msg(1, send) + msg(2, b"\x00"),
                        msg(1, send) + msg(2, b"\x08\x01"),
                        msg(1, send) + msg(2, b"\x0a"),
                        msg(1, send),
                        msg(1, send) + msg(2, msg(1, b"bad")),
                        msg(1, b"/celestia.fibre.v1.MsgDepositToEscrow"),
                    )
                ]
            payloads = [b'{"type":1,"data":"' + b64encode(v) + b'"}' for v in values]
        items = [
            tx(0, i, receive(key, a, i + 8, i + 1, p)) for i, p in enumerate(payloads)
        ]
        return (
            [[], *[[t] for t in items]],
            [0] * len(items),
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
                for name in (b"NextSequenceReceive", b"PacketAcknowledgements")
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in (
            "ok",
            "encoding",
            "metadata",
            "disabled",
            "missing",
            "parse",
            "bytes",
            "wire",
            "any",
        ):
            run(net, mode)
