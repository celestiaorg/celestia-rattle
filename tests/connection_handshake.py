"""Connection proof sequences and rollback on each side of an IBC handshake."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg, num
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg
from channel_handshake import NOW


def handshake(key, signer, responder, bad=0, *, offered=(), selected=None):
    client = b"06-solomachine-0"
    remote = b"07-tendermint-3"
    local = b"connection-1"
    peer = b"connection-9"
    prefix = b"/ibc.core.connection.v1.MsgConnectionOpen"
    version = msg(1, b"1") + msg(2, b"ORDER_ORDERED") + msg(2, b"ORDER_UNORDERED")
    version = selected or version
    versions = offered or (version,)
    store = msg(3, msg(1, b"ibc"))
    height = num(2, 1)

    def proof(seq, state):
        path = b"connections/" + peer
        cp = msg(1, client) + (msg(2, local) if state != 1 else b"") + store
        values = versions if state == 1 else (version,)
        value = (
            msg(1, remote)
            + b"".join(msg(2, v) for v in values)
            + num(3, state)
            + msg(4, cp)
        )
        doc = (
            num(1, seq)
            + num(2, NOW + seq)
            + msg(3, b"tester")
            + msg(4, path)
            + msg(5, value)
        )
        sig = key.sign(doc + (b"." if state == bad else b""))
        return msg(1, msg(1, num(1, 1) + msg(2, sig))) + num(2, NOW + seq)

    if responder:
        return (
            any_msg(
                prefix + b"Try",
                msg(1, client)
                + msg(4, msg(1, remote) + msg(2, peer) + store)
                + b"".join(msg(6, v) for v in versions)
                + msg(7, height)
                + msg(8, proof(1, 1))
                + msg(12, signer),
            ),
            any_msg(
                prefix + b"Confirm",
                msg(1, local) + msg(2, proof(2, 3)) + msg(3, height) + msg(4, signer),
            ),
        )
    return (
        any_msg(
            prefix + b"Init",
            msg(1, client)
            + msg(2, msg(1, remote) + store)
            + (msg(3, offered[0]) if offered else b"")
            + msg(5, signer),
        ),
        any_msg(
            prefix + b"Ack",
            msg(1, local)
            + msg(2, peer)
            + msg(3, version)
            + msg(5, height)
            + msg(6, proof(1, 2))
            + msg(10, signer),
        ),
    )


def run(net, responder):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)

    def scenario(a, b, keys, tx, legacy):
        first, second = handshake(key, a, responder)
        bad = handshake(key, a, responder, 3 if responder else 2)[1]
        items = [second, first, bad, second, second]
        codes = [3, 0, 5, 0, 6]
        if responder:
            items.insert(0, handshake(key, a, True, 1)[0])
            codes.insert(0, 5)
        return (
            [[], *[[tx(0, i, item)] for i, item in enumerate(items)]],
            codes,
            lambda h: [msg(6, msg(2, b"/ibc.core.connection.v1.Query/Connections"))],
        )

    compare(net, scenario, configure)

    from gas_steps import isolated, walk, second_block

    make = None

    def start(a, b, keys, tx, legacy):
        nonlocal make
        first, second = handshake(key, a, responder)

        def make(limit):
            return tx(0, 1, second, gas=limit)

        return [[tx(0, 0, first)], []], [0], lambda h: []

    records = compare(net, start, configure)
    second_block(
        net,
        "connection confirm" if responder else "connection ack",
        records,
        make,
        45000,
    )
    a, _, check = isolated(net, configure)
    walk(
        net,
        "connection try" if responder else "connection init",
        check,
        handshake(key, a, responder)[0],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for side in (False, True):
            run(net, side)
