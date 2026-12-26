"""Remote transfers to module accounts, which cannot receive funds.

Anyone can send tokens from another chain to such an address, and anyone can
deliver the message here. Go refuses it with an error of the bank module.
"""

import hashlib

from protocol import msg, num
from signed_scenario import compare
from signed_warp import deliver, identifier, setup_warp

MODULES = (
    b"warp fee_collector distribution mint bonded_tokens_pool gov hyperlane "
    b"not_bonded_tokens_pool transfer interchainaccounts forwarding fibre icahost "
    b"zkism minfee signal blob evidence nft"
).split()


def scenario(a, b, keys, tx, legacy):
    def call(name, data, who=a):
        return msg(1, b"/hyperlane." + name + b".v1.Msg" + data[0]) + msg(
            2, msg(1, who) + data[1]
        )

    setup, create, enroll, packet, mailbox, _ = setup_warp(a, keys, identifier, call)
    router = b"0x" + b"ab" * 32
    coins = identifier(b"router_app", 1, 1)
    locked = [
        call(b"warp", (b"CreateCollateralToken", msg(2, mailbox) + msg(3, b"utia"))),
        call(
            b"warp",
            (
                b"EnrollRemoteRouter",
                msg(2, coins) + msg(3, num(1, 6) + msg(2, router) + msg(3, b"1000")),
            ),
        ),
        call(
            b"warp",
            (
                b"RemoteTransfer",
                msg(2, coins)
                + num(3, 6)
                + msg(4, router)
                + msg(5, b"5000")
                + msg(7, b"1000")
                + msg(8, msg(1, b"utia") + msg(2, b"1")),
            ),
        ),
    ]
    blocks = [[tx(0, 0, *setup), tx(0, 1, create, enroll), tx(0, 2, *locked)]]
    items = []
    for n, name in enumerate(MODULES):
        user = hashlib.sha256(name).digest()[:20].rjust(32, b"\0")
        for token in (packet[45:77], bytes.fromhex(coins[2:].decode())):
            body = packet[:1] + (len(items)).to_bytes(4) + packet[5:45] + token
            for amount in (1, 0) if n < 2 else (1,):
                items.append(deliver(a, mailbox, body + user + amount.to_bytes(32)))
    txs = [tx(0, 3 + i, item) for i, item in enumerate(items)]
    blocks += [txs[i : i + 8] for i in range(0, len(txs), 8)]
    return blocks, None, lambda h: []


if __name__ == "__main__":
    for v in (9, 10, 11):
        net = "v9-empty" if v == 9 else "empty"
        compare(net, scenario, recorded="warp-blocked", version=v)
