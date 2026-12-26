"""Acknowledgements and timeouts that name an interchain account host channel.

The host never sends packets, so Go finds no commitment and does nothing. Any
relayer can send such a message.
"""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_upgrade import NOW, host
from protocol import msg, num
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg

URL = b"/ibc.core.channel.v1.Msg"


def run(version):
    key = Ed25519PrivateKey.from_private_bytes(bytes([7]) * 32)

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)

    def scenario(a, b, keys, tx, legacy):
        def packet(
            port, channel, peer=b"icacontroller-owner", far=b"channel-8", late=1
        ):
            return msg(
                1,
                num(1, 1)
                + msg(2, port)
                + msg(3, channel)
                + msg(4, peer)
                + msg(5, far)
                + msg(6, b"{}")
                + msg(7, b"")
                + num(8, late),
            )

        items = []
        for args in (
            (b"icahost", b"channel-2"),
            (b"icahost", b"channel-2", b"icacontroller-owner", b"channel-8", 1 << 62),
            (b"icahost", b"channel-2", b"icacontroller-other"),
            (b"icahost", b"channel-9"),
            (b"icahost", b"channel-0"),
            (b"other", b"channel-2"),
        ):
            p = packet(*args)
            proof = b"\x0a\x00"
            items += [
                any_msg(
                    URL + b"Acknowledgement",
                    p
                    + msg(2, b'{"result":"AQ=="}')
                    + msg(3, proof)
                    + msg(4, num(2, 1))
                    + msg(5, a),
                ),
                any_msg(
                    URL + b"Timeout",
                    p + msg(2, proof) + msg(3, num(2, 1)) + num(4, 1) + msg(5, a),
                ),
                any_msg(
                    URL + b"TimeoutOnClose",
                    p
                    + msg(2, proof)
                    + msg(3, proof)
                    + msg(4, num(2, 1))
                    + num(5, 1)
                    + msg(6, a),
                ),
            ]
        return (
            [[], *[[tx(0, i, item)] for i, item in enumerate(items)]],
            None,
            lambda h: [],
        )

    net = "v9-empty" if version == 9 else "empty"
    compare(net, scenario, configure, recorded="ica-settle", version=version)


if __name__ == "__main__":
    for v in (9, 10, 11):
        run(v)
