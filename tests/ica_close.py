"""Verify close proofs on ICA host channels during each upgrade phase."""

from ica_upgrade import actions, host, NOW, HOST, version, PEER, channel
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg, num
from settlement_proofs import changed


def run(net, mode):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)

    def scenario(a, b, keys, tx, legacy):
        steps = {"normal": 0, "flushing": 1, "complete": 2}[mode]
        items = actions(key, a, b, "open")[:steps]
        seq = 1 + len(items) * 2
        remote = channel(4, HOST, b"connection-4", version=version(b, "proto3"), seq=41)
        doc = (
            num(1, seq)
            + num(2, NOW + seq)
            + msg(3, b"tester")
            + msg(4, b"channelEnds/" + PEER)
            + msg(5, remote)
        )
        proof = msg(1, msg(1, num(1, 1) + msg(2, key.sign(doc)))) + num(2, NOW + seq)
        prefix = b"/ibc.core.channel.v1.MsgChannelClose"
        init = any_msg(prefix + b"Init", HOST + msg(3, a))

        def confirm(p):
            return any_msg(
                prefix + b"Confirm",
                HOST + msg(3, p) + msg(4, num(2, 1)) + msg(5, a) + num(6, 41),
            )

        items.extend([init, confirm(changed(proof)), confirm(proof), confirm(proof)])
        codes = [0] * steps + [8, 5, 0, 5]
        return (
            [[], *[[tx(0, i, item)] for i, item in enumerate(items)]],
            codes,
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
                for name in (b"Channel", b"Upgrade", b"UpgradeError")
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("normal", "flushing", "complete"):
            run(net, mode)
