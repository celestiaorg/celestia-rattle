"""Close a transfer channel using the same remote state as TimeoutOnClose."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from signed_forwarding import setup, settlement
from signed_scenario import compare
from signed_spend import any_msg
from protocol import msg, num, fields
from settlement_proofs import changed


def close(a, b, key, now, signer):
    port = msg(1, b"transfer")
    channel = port + msg(2, b"channel-0")

    def init(path):
        return any_msg(
            b"/ibc.core.channel.v1.MsgChannelCloseInit", path + msg(3, signer)
        )

    packet = settlement(a, b, key, now, True, on_close=True)
    timeout = dict(fields(dict(fields(packet))[2]))

    def confirm(proof):
        return any_msg(
            b"/ibc.core.channel.v1.MsgChannelCloseConfirm",
            channel
            + msg(3, proof)
            + msg(4, timeout[4])
            + msg(5, signer)
            + num(6, timeout[7]),
        )

    return (
        init(channel),
        confirm(timeout[3]),
        confirm(changed(timeout[3])),
        init(port + msg(2, b"channel-55")),
    )


def run(net):
    key = Ed25519PrivateKey.generate()
    now = 1750000000000000000

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), now)

    def scenario(a, b, keys, tx, legacy):
        init, confirm, invalid, missing = close(a, b, key, now, a)
        items = [missing, init, invalid, confirm, confirm]
        return (
            [[], *[[tx(0, i, item)] for i, item in enumerate(items)]],
            [7, 8, 5, 0, 5],
            lambda h: [msg(6, msg(2, b"/ibc.core.channel.v1.Query/Channels"))],
        )

    compare(net, scenario, configure)

    from gas_steps import isolated, walk

    a, b, check = isolated(net, configure)
    _, confirm, _, _ = close(a, b, key, now, a)
    walk(net, "channel close confirm", check, confirm)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
