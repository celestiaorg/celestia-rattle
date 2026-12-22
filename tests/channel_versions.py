"""Compare channel negotiation and rollback of failed transfer callbacks."""

from channel_handshake import handshake, NOW
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from signed_forwarding import setup
from signed_scenario import compare
from protocol import msg


def run(net, responder):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)

    def scenario(a, b, keys, tx, legacy):
        ordered, _ = handshake(key, a, responder, order=2)
        alt, alt_ack = handshake(key, a, responder, version=b"ics20-2")
        if responder:
            # Try negotiates the local version even with a different remote version.
            cases = [ordered, alt, alt_ack]
            codes = [6, 0, 0]
        else:
            default, _ = handshake(key, a, False, version=b"  ")
            _, ack = handshake(key, a, False)
            cases = [ordered, alt, default, alt_ack, ack]
            codes = [6, 4, 0, 4, 0]
        return (
            [[], *[[tx(0, i, item)] for i, item in enumerate(cases)]],
            codes,
            lambda h: [msg(6, msg(2, b"/ibc.core.channel.v1.Query/Channels"))],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for responder in (False, True):
            run(net, responder)
