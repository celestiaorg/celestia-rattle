"""Signed IBC connection feature negotiation using solo-machine proofs."""

from connection_handshake import handshake, NOW
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare


def version(*features, id=b"1"):
    return msg(1, id) + b"".join(msg(2, f) for f in features)


def run(net, responder):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)

    def scenario(a, b, keys, tx, legacy):
        ordered = b"ORDER_ORDERED"
        unordered = b"ORDER_UNORDERED"
        only = version(ordered)
        other = version(unordered)
        unknown = version(b'other"feature', id=b"2")
        incompatible = version(b"not-supported")

        def pair(*offer, chosen=only):
            return handshake(key, a, responder, offered=offer, selected=chosen)

        if responder:
            first, second = pair(unknown, version(b"new", ordered, ordered))
            items = [
                pair(unknown)[0],
                pair(incompatible, only)[0],
                pair(version())[0],
                first,
                second,
            ]
            codes = [10, 10, 10, 0, 0]
        else:
            first, second = pair(only)
            items = [
                pair(unknown)[0],
                pair(incompatible)[0],
                pair(version())[0],
                first,
                pair(only, chosen=other)[1],
                pair(only, chosen=version())[1],
                second,
            ]
            codes = [9, 9, 9, 0, 6, 6, 0]
        return (
            [[], *[[tx(0, i, item)] for i, item in enumerate(items)]],
            codes,
            lambda h: [msg(6, msg(2, b"/ibc.core.connection.v1.Query/Connections"))],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for side in (False, True):
            run(net, side)
