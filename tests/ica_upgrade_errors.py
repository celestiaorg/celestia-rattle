"""Retry each ICA upgrade step after a proof error or previous state transition."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare
from ica_upgrade import actions, host, NOW, HOST


def run(net, mode):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)

    def scenario(a, b, keys, tx, legacy):
        steps = actions(key, a, b, mode)
        items = []
        for step, action in enumerate(steps):
            for seq in ((1, 2), (3, 4), (5,))[step]:
                items.append(actions(key, a, b, mode, bad=seq)[step])
            items.extend([action, action])
        return (
            [[], *[[tx(0, i, it)] for i, it in enumerate(items)]],
            [5, 5, 0, 5, 5, 5, 0] + ([6] if mode == "ack" else [5, 5, 0, 5]),
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
                for name in (b"Channel", b"Upgrade", b"UpgradeError")
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("open", "ack"):
            run(net, mode)
