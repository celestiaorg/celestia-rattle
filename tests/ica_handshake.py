"""Check ICA controller-only callbacks, channel proofs and host permissions."""

from channel_handshake import NOW, handshake
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_upgrade import HOST, host, version
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare


def run(net, mode):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        if mode in ("ack", "confirm", "disabled", "duplicate"):
            host(g, b)
            ch = g["ibc"]["channel_genesis"]["channels"][-1]
            ch.update(
                state="STATE_INIT" if mode == "ack" else "STATE_TRYOPEN",
                upgrade_sequence="0",
            )
            ch["counterparty"]["channel_id"] = "" if mode == "ack" else "channel-12"
            if mode == "duplicate":
                ch["state"] = "STATE_OPEN"
            if mode == "disabled":
                g["interchainaccounts"]["host_genesis_state"]["params"][
                    "host_enabled"
                ] = False

    def scenario(a, b, keys, tx, legacy):
        def pair(bad=None):
            return handshake(
                key,
                a,
                mode not in ("ack", "init"),
                bad,
                version=version(b, "proto3"),
                order=1 if mode == "unordered" else 2,
                peer_port=b"arbitrary" if mode == "port" else b"icacontroller-owner",
                local_port=b"icahost",
                confirm_version=version(b, "proto3"),
                confirm_seq=1,
            )

        first, second = pair()
        if mode in ("init", "unordered", "port", "try"):
            items = [pair(1)[0], first] if mode != "init" else [first]
            codes = [5] if mode == "init" else [5, 0]
        else:
            items = [pair(2 if mode == "ack" else 3)[1], second]
            codes = [5, dict(confirm=0, disabled=2, duplicate=5, ack=5)[mode]]
        return (
            [[], *[[tx(0, i, item)] for i, item in enumerate(items)]],
            codes,
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/Channel"))
            ],
        )

    compare(net, scenario, configure)


modes = ("init", "ack", "try", "unordered", "port", "confirm", "disabled", "duplicate")
if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in modes:
            run(net, mode)
