"""Interchain account messages whose type names no signer.

Go refuses the packet before it looks for a handler, so that the code in the
acknowledgement, which is part of the state, is the one of the signer lookup.
"""

from base64 import b64encode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_packets import receive
from ica_upgrade import NOW, host
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg

RESPONSE = b"/hyperlane.warp.v1.MsgSetTokenResponse"


def run(version):
    key = Ed25519PrivateKey.from_private_bytes(bytes([7]) * 32)

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        state = g["interchainaccounts"]["host_genesis_state"]
        state["params"]["allow_messages"] = ["*"]
        state["interchain_accounts"] = [
            {
                "connection_id": "connection-0",
                "port_id": "icacontroller-owner",
                "account_address": b.decode(),
            }
        ]

    def scenario(a, b, keys, tx, legacy):
        coin = msg(1, b"utia") + msg(2, b"1")
        send = any_msg(
            b"/cosmos.bank.v1beta1.MsgSend", msg(1, b) + msg(2, a) + msg(3, coin)
        )
        response = any_msg(RESPONSE, b"")
        bodies = [
            msg(1, response),
            msg(1, send) + msg(1, response),
            msg(
                1,
                any_msg(b"/cosmos.authz.v1beta1.MsgExec", msg(1, b) + msg(2, response)),
            ),
            msg(1, send),
        ]
        payloads = [b'{"type":1,"data":"' + b64encode(x) + b'"}' for x in bodies]
        items = [
            tx(0, i, receive(key, a, i + 8, i + 1, p)) for i, p in enumerate(payloads)
        ]
        return [[], *[[t] for t in items]], None, lambda h: []

    net = "v9-empty" if version == 9 else "empty"
    compare(net, scenario, configure, recorded="ica-signers", version=version)


if __name__ == "__main__":
    for v in (9, 10, 11):
        run(v)
