"""Reject ICA upgrade offers on incompatible local connections."""

from copy import deepcopy
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare
from ica_upgrade import actions, host, NOW, HOST, version


def run(net):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        cg = g["ibc"]["connection_genesis"]
        for i in range(1, 4):
            c = deepcopy(cg["connections"][0])
            c["id"] = f"connection-{i}"
            if i == 1:
                c["state"] = "STATE_INIT"
            if i == 2:
                c["versions"] *= 2
            if i == 3:
                c["versions"][0]["features"] = ["ORDER_UNORDERED"]
            cg["connections"].append(c)
            cg["client_connection_paths"][0]["paths"].append(c["id"])
        cg["next_connection_sequence"] = "4"

    def scenario(a, b, keys, tx, legacy):
        def offer(**kw):
            return actions(key, a, b, "open", **kw)[0]

        items = [
            offer().replace(b"connection-0", f"connection-{i}".encode(), 1)
            for i in (1, 2, 3, 8)
        ]
        items.extend(
            [
                offer(remote=b"connection-9"),
                offer(offered=version(a, "proto3json")),
                offer(),
            ]
        )
        codes = [6, 9, 9, 3, 31, 13, 0]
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
        run(net)
