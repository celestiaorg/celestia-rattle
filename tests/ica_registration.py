"""Negotiate ICA account registration metadata on a signed channel open."""

from channel_handshake import NOW, handshake
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_upgrade import HOST, host, version
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare


def run(net, variant):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        state = g["interchainaccounts"]["host_genesis_state"]
        if variant == 4:
            state["params"]["host_enabled"] = False
        if variant == 5:
            host(g, b)
            state["active_channels"] = [
                {
                    "connection_id": "connection-0",
                    "port_id": "icacontroller-owner",
                    "channel_id": "channel-2",
                    "is_middleware_enabled": False,
                }
            ]

    def scenario(a, b, keys, tx, legacy):
        def offer(raw):
            return handshake(
                key,
                a,
                True,
                version=raw,
                order=2,
                peer_port=b"icacontroller-owner",
                local_port=b"icahost",
            )[0]

        raw = version(b"", "proto3json")
        offers = [
            b"null",
            raw.replace(b"proto3json", b"bad"),
            raw.replace(b"sdk_multi_msg", b"bad"),
            raw.replace(b"connection-0", b"connection-8"),
            version(b"bad!", "proto3"),
            raw.replace(b"ics27-1", b"bad"),
            raw,
        ]
        codes = [18, 18, 2, 8, 13, 12, 0]
        if 1 <= variant <= 3:
            offers = [[b"bad", b'{"unknown":"x"}', version(b, "proto3")][variant - 1]]
            codes = [0]
        if variant >= 4:
            offers = [raw]
            codes = [2 if variant == 4 else 10]
        return (
            [[], *[[tx(0, i, offer(it))] for i, it in enumerate(offers)]],
            codes,
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/Channel"))
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for variant in range(6):
            run(net, variant)
