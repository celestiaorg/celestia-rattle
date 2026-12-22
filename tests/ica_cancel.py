"""Exercise channel upgrade cancellation, receipt sequence checks and rollback."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_upgrade import HOST, NOW, PEER, actions, channel, host, version
from protocol import msg, num
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg


def cancel(
    key,
    signer,
    step,
    seq=35,
    bad=False,
    empty=False,
    timeout=False,
    proof_time=NOW,
    state=3,
    remote_version=None,
):
    value = num(1, seq) + msg(2, b"rejected")
    path = b"channelUpgrades/upgradeError/"
    if timeout:
        value = channel(
            state,
            HOST,
            b"connection-4",
            version=remote_version or version(signer, "proto3"),
            seq=seq,
        )
        path = b"channelEnds/"
    time = proof_time + step
    doc = (
        num(1, step)
        + num(2, time)
        + msg(3, b"tester")
        + msg(4, path + PEER)
        + msg(5, value)
    )
    proof = msg(
        1, msg(1, num(1, 1) + msg(2, key.sign(doc + (b"." if bad else b""))))
    ) + num(2, time)
    url = b"/ibc.core.channel.v1.MsgChannelUpgrade" + (
        b"Timeout" if timeout else b"Cancel"
    )
    return any_msg(
        url,
        HOST
        + msg(3, value)
        + (b"" if empty else msg(4, proof))
        + msg(5, num(2, 1))
        + msg(6, signer),
    )


def run(net, complete):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)

    def scenario(a, b, keys, tx, legacy):
        def receipt(**kwargs):
            return cancel(key, a, 5 if complete else 3, **kwargs)

        items = [
            receipt(),
            receipt(timeout=True),
            *actions(key, a, b, "open")[: 2 if complete else 1],
            receipt(empty=True),
            receipt(seq=34),
            receipt(timeout=True),
            receipt(bad=True),
            receipt(seq=36),
            receipt(),
        ]
        codes = (
            [30, 5, 0]
            + ([0] if complete else [])
            + [2, 29, 39, 5]
            + ([29, 0] if complete else [0, 30])
        )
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
        for complete in (False, True):
            run(net, complete)
