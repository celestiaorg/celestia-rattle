"""A failed unescrow must leave the solo-machine proof and packet usable."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from signed_forwarding import escrow, settlement, setup
from signed_scenario import compare


def run(net, deficit=False):
    now = 1750000000000000000
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        if deficit:
            escrow(g, a, b, key.public_key().public_bytes_raw(), now)
            g["transfer"]["total_escrowed"][0]["amount"] = "4000"
        else:
            setup(g, a, b, key.public_key().public_bytes_raw(), now)

    def scenario(a, b, keys, tx, legacy):
        def settle(timeout=False, **kwargs):
            return settlement(a, b, key, now, timeout, **kwargs)

        items = [
            settle(),
            settle(True),
            settle(True, on_close=True),
            settle(direct_ack=b'{"result":"AQ=="}'),
        ]
        return (
            [[], [tx(0, i, item) for i, item in enumerate(items)]],
            [111222 if deficit else 5] * 3 + [0],
            lambda h: [],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
        run(net, True)
