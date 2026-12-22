"""Use signed counterparty timestamps after the local upgrade deadline."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_cancel import cancel
from ica_upgrade import HOST, NOW, actions, host, version
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare


def run(net, complete):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)

    def scenario(a, b, keys, tx, legacy):

        later = 1_800_000_000_000_000_000

        def timeout(**kwargs):
            return cancel(
                key, a, 5 if complete else 3, timeout=True, proof_time=later, **kwargs
            )

        items = [
            *actions(key, a, b, "open", proof_time=later)[: 2 if complete else 1],
            timeout(state=6),
            timeout(seq=34),
            timeout(remote_version=version(b, "proto3json")),
            timeout(bad=True),
            timeout(state=5 if complete else 3),
        ]
        codes = [0] * (1 + int(complete)) + [5, 29, 37, 5, 0]
        return (
            [
                [],
                *[
                    [tx(0, i - (i > 1 + int(complete)), item)]
                    for i, item in enumerate(items)
                ],
            ],
            codes,
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
                for name in (b"Channel", b"Upgrade", b"UpgradeError")
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for complete in (False, True):
            run(net, complete)
