"""Authenticate incoming ICS20 packets with a solo-machine commitment proof."""

from hashlib import sha256
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from gas_steps import second_block
from protocol import msg, num, fields
from signed_forwarding import setup, data
from signed_scenario import compare
from signed_spend import any_msg


def run(
    net,
    duplicate=False,
    sweep=False,
    variants=None,
    disabled=False,
    codes=None,
    gas=300000,
    customize=None,
):
    key = Ed25519PrivateKey.generate()
    now = 1750000000000000000

    def configure(g, a, b):
        setup(
            g, a, b, key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw), now
        )

        if customize:
            customize(g)
        if disabled:
            g["transfer"]["params"]["receive_enabled"] = False

    make = None

    def scenario(a, b, keys, tx, legacy):
        nonlocal make

        def recv(n, seq, payload=None):
            if payload is None:
                payload = data(a, b)
            deadline = 1900000000000000000
            packet = (
                num(1, n)
                + msg(2, b"transfer")
                + msg(3, b"channel-8")
                + msg(4, b"transfer")
                + msg(5, b"channel-0")
                + msg(6, payload)
                + msg(7)
                + num(8, deadline)
            )
            path = (
                f"commitments/ports/transfer/channels/channel-8/sequences/{n}".encode()
            )
            digest = sha256(
                deadline.to_bytes(8) + bytes(16) + sha256(payload).digest()
            ).digest()
            doc = (
                num(1, seq)
                + num(2, now + seq)
                + msg(3, b"tester")
                + msg(4, path)
                + msg(5, digest)
            )
            proof = msg(1, msg(1, num(1, 1) + msg(2, key.sign(doc)))) + num(
                2, now + seq
            )
            return any_msg(
                b"/ibc.core.channel.v1.MsgRecvPacket",
                msg(1, packet) + msg(2, proof) + msg(3, num(2, 1)) + msg(4, a),
            )

        if variants:
            payloads = variants(a, b)
            items = [
                tx(0, i, recv(i + 3, i + 1, v), gas=gas) for i, v in enumerate(payloads)
            ]
            return (
                [[], *[items[i : i + 3] for i in range(0, len(items), 3)]],
                codes or [0] * len(items),
                lambda h: [],
            )
        incoming = recv(3, 1)
        if sweep:

            def make(gas):
                return tx(0, 0, incoming, gas=gas)

            return [[], []], [], lambda h: []
        messages = [recv(2, 1), incoming] if duplicate else [incoming]

        def checks(h):
            if h != 1:
                return []
            return [
                msg(8, msg(1, tx(0, 0, *messages))),
                msg(8, msg(1, tx(0, 1, incoming)) + num(2, 1)),
            ]

        return (
            [[], [tx(0, 0, *messages)], [tx(0, 1, recv(3, 2)), tx(0, 2, recv(4, 2))]],
            [0, 0, 0],
            checks,
        )

    records = compare(net, scenario, configure)
    if variants:
        return records
    if sweep:
        second_block(net, "receive", records, make)
    else:
        codes = [
            dict(fields(next(fields(r))[1])).get(1, 0)
            for q, r, _ in records
            if next(fields(q))[0] == 8
        ]
        assert codes == [0, 22], codes


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
        run(net, duplicate=True)
        run(net, sweep=True)
