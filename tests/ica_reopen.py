"""Reopen a closed ICA channel with stored channel and account mappings."""

from channel_handshake import NOW, handshake
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_upgrade import host, version
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare
from signed_check import bech32


def run(net, mode):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        g["ibc"]["channel_genesis"]["channels"][-1]["state"] = "STATE_CLOSED"
        state = g["interchainaccounts"]["host_genesis_state"]
        pair = dict(connection_id="connection-0", port_id="icacontroller-owner")
        state["active_channels"] = [
            dict(
                pair,
                channel_id="channel-77" if mode == "dangling" else "channel-2",
                is_middleware_enabled=False,
            )
        ]
        if mode in ("bad", "base", "absent"):
            addr = {
                "bad": "bad",
                "base": b.decode(),
                "absent": bech32(bytes([27]) * 20).decode(),
            }[mode]
            state["interchain_accounts"] = [dict(pair, account_address=addr)]

    def scenario(a, b, keys, tx, legacy):
        def attempt(seq):
            return handshake(
                key,
                a,
                True,
                version=version(b"", "proto3"),
                order=2,
                peer_port=b"icacontroller-owner",
                local_port=b"icahost",
                try_seq=seq,
            )[0]

        codes = {
            "dangling": [111222],
            "bad": [111222],
            "base": [19],
            "absent": [19],
            "closed": [0, 0],
        }[mode]
        return (
            [[], *[[tx(0, i, attempt(i + 1))] for i in range(len(codes))]],
            codes,
            lambda h: [
                msg(
                    6,
                    msg(1, msg(1, b"icahost") + msg(2, channel))
                    + msg(2, b"/ibc.core.channel.v1.Query/Channel"),
                )
                for channel in (b"channel-2", b"channel-3", b"channel-4")
            ],
        )

    compare(net, scenario, configure)


modes = ("closed", "dangling", "bad", "base", "absent")
if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in modes:
            run(net, mode)
