"""Exercise both ends of a transfer handshake with signed solo-machine state proofs."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg, num
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg

NOW = 1750000000000000000


def handshake(
    key,
    signer,
    responder,
    bad_state=None,
    version=b"ics20-1",
    order=1,
    peer_port=b"transfer",
    hop=b"connection-0",
    local_port=b"transfer",
    confirm_version=b"ics20-1",
    confirm_seq=2,
    try_seq=1,
    upgrade_sequence=0,
):
    local = b"channel-2"
    peer = b"channel-12"
    port = msg(1, local_port)
    prefix = b"/ibc.core.channel.v1.MsgChannelOpen"

    def channel(state, connection, counterparty=b""):
        cp = msg(1, peer_port if connection == hop else local_port) + (
            msg(2, counterparty) if counterparty else b""
        )
        return (
            num(1, state)
            + num(2, order)
            + msg(3, cp)
            + msg(4, connection)
            + msg(5, confirm_version if state == 3 else version)
            + (
                num(6, upgrade_sequence)
                if upgrade_sequence and connection == hop
                else b""
            )
        )

    def proof(seq, state):
        path = b"channelEnds/ports/" + peer_port + b"/channels/" + peer
        value = channel(state, b"connection-4", local if state != 1 else b"")
        doc = (
            num(1, seq)
            + num(2, NOW + seq)
            + msg(3, b"tester")
            + msg(4, path)
            + msg(5, value)
        )
        return msg(
            1,
            msg(
                1,
                num(1, 1)
                + msg(2, key.sign(doc + (b"." if state == bad_state else b""))),
            ),
        ) + num(2, NOW + seq)

    height = num(2, 1)
    if responder:
        first = any_msg(
            prefix + b"Try",
            port
            + msg(3, channel(2, hop, peer))
            + msg(4, version)
            + msg(5, proof(try_seq, 1))
            + msg(6, height)
            + msg(7, signer),
        )
        second = any_msg(
            prefix + b"Confirm",
            port
            + msg(2, local)
            + msg(3, proof(confirm_seq, 3))
            + msg(4, height)
            + msg(5, signer),
        )
    else:
        first = any_msg(
            prefix + b"Init",
            port + msg(2, channel(1, hop)) + msg(3, signer),
        )
        second = any_msg(
            prefix + b"Ack",
            port
            + msg(2, local)
            + msg(3, peer)
            + msg(4, version)
            + msg(5, proof(1, 2))
            + msg(6, height)
            + msg(7, signer),
        )
    return first, second


def run(net, responder):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)

    def scenario(a, b, keys, tx, legacy):
        first, second = handshake(key, a, responder)
        _, bad_second = handshake(key, a, responder, 3 if responder else 2)
        items = [second, first, bad_second, second, second]
        codes = [7, 0, 5, 0, 5]
        if responder:
            items.insert(0, handshake(key, a, responder, 1)[0])
            codes.insert(0, 5)
        return (
            [[], *[[tx(0, i, it)] for i, it in enumerate(items)]],
            codes,
            lambda h: [msg(6, msg(2, b"/ibc.core.channel.v1.Query/Channels"))],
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
        net, "channel confirm" if responder else "channel ack", records, make, 45000
    )
    if responder:
        a, _, check = isolated(net, configure)
        walk(net, "channel try", check, handshake(key, a, True)[0])


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for responder in (False, True):
            run(net, responder)
