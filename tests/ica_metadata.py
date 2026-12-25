"""Validate ICS-27 metadata before committing the upgrade."""

import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_upgrade import HOST, NOW, actions, host, version
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare


def run(net, variant=0):
    key = Ed25519PrivateKey.generate()
    current = None

    def configure(g, a, b):
        nonlocal current
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        if variant == 3:
            g["interchainaccounts"]["host_genesis_state"]["params"]["host_enabled"] = (
                False
            )
        if variant >= 4:
            ch = g["ibc"]["channel_genesis"]["channels"][-1]
            ch["version"] = [
                ch["version"].replace("connection-4", "connection-9"),
                ch["version"].replace("connection-0", "connection-9"),
                "invalid",
            ][variant - 4]
            current = ch["version"].encode()

    def scenario(a, b, keys, tx, legacy):
        raw = version(b, "proto3json")

        def edit(**kw):
            return json.dumps(dict(json.loads(raw), **kw)).encode()

        offers = [
            b'{"version":1e400,' + raw[1:],
            b'{"version":' + b"[" * 128 + b"0" + b"]" * 128 + b"," + raw[1:],
            b"bad",
            b"[]",
            b"null",
            edit(extra=""),
            edit(version=1),
            edit(encoding=None),
            edit(tx_type="unknown"),
            edit(controller_connection_id="x"),
            edit(host_connection_id="x"),
            edit(address="a!"),
            edit(address="b" * 129),
            edit(version="ics27-2"),
            edit(address=""),
            edit(address=None),
            raw,
        ]
        if variant == 1:
            offers = [
                raw.replace(b"_connection_id", b"ConnectionId").replace(
                    b"tx_type", b"txType"
                )
            ]
        if variant == 2:
            offers = [raw + b" trailing"]
        if variant >= 3:
            offers = [raw]
        items = [
            actions(key, a, b, "open", offered=o, current=current)[0] for o in offers
        ]
        codes = (
            [[0, 0, 0, 2, 8, 11, 2][variant]]
            if variant
            else [2, 2, 2, 2, 18, 2, 2, 18, 2, 8, 8, 13, 13, 12, 13, 13, 0]
        )
        return (
            [[], *[[tx(0, i, it)] for i, it in enumerate(items)]],
            codes,
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
                for name in (b"Channel", b"Upgrade", b"UpgradeError")
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for variant in range(7):
            run(net, variant)
