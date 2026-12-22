"""Authenticate and execute ordered multi-message ICA packets in one cache."""

from base64 import b64encode

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_packets import receive
from ica_upgrade import HOST, NOW, host
from protocol import msg
from signed_forwarding import setup
from signed_scenario import compare
from signed_spend import any_msg, coin
from test_bank import send


def run(net, mode):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)
        state = g["interchainaccounts"]["host_genesis_state"]
        state["interchain_accounts"] = [
            {
                "connection_id": "connection-0",
                "port_id": "icacontroller-owner",
                "account_address": b.decode(),
            }
        ]
        if mode == "wildcard":
            state["params"]["allow_messages"] = ["*"]

    def scenario(a, b, keys, tx, legacy):
        def packet(*items):
            raw = b"".join(msg(1, item) for item in items)
            return b'{"type":1,"data":"' + b64encode(raw) + b'"}'

        pay = send(b, a, 55)
        over = send(b, a, 1_000_000)
        other = send(a, b, 23)
        community = any_msg(
            b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
            msg(1, coin(20)) + msg(2, b),
        )
        packets = [
            packet(pay),
            packet(other),
            packet(pay, other),
            packet(pay, over),
            packet(pay, pay),
            packet(community),
            packet(pay, community),
            packet(community, over),
            packet(send(b, b"bad", 2)),
            packet(send(b, a, 0)),
            packet(send(b, a, -3)),
            packet(pay),
        ]
        if mode == "wildcard":
            packets.insert(0, packet(b""))
        return (
            [
                [],
                *[
                    [tx(0, i, receive(key, a, 8 + i, 1 + i, p))]
                    for i, p in enumerate(packets)
                ],
            ],
            [0] * len(packets),
            lambda h: [
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
                for name in (b"NextSequenceReceive", b"PacketAcknowledgements")
            ],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("normal", "wildcard"):
            run(net, mode)
