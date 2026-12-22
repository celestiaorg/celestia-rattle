"""Observe stale ICA upgrade receipts and retry with the next solo proof."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare
from ica_upgrade import actions, host, NOW, HOST


def run(net, sequence):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)

    def scenario(a, b, keys, tx, legacy):
        # InitGenesis resets the channel upgrade sequence. An actual first
        # upgrade establishes sequence 35 and consumes five solo proofs.
        items = actions(key, a, b, "open")

        def upgrade(n, offset=5, bad=0):
            return actions(
                key, a, b, "open", bad, sequence=n, offset=offset, reverse=True
            )

        if sequence <= 35:
            items.extend(
                [
                    upgrade(sequence, bad=6)[0],
                    upgrade(sequence, bad=7)[0],
                    upgrade(sequence, 6)[0],
                    *upgrade(36, 6),
                ]
            )
            codes = [0, 0, 0, 5, 0, 111222, 0, 0, 0]
        else:
            items.extend(upgrade(sequence))
            codes = [0] * 6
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
        for sequence in (34, 35, 36, 39):
            run(net, sequence)
