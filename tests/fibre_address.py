"""The address of the Fibre module, which celestia-app v9 treats as any other.

Mainnet ran v9 without the module, so its address could receive funds there.
"""

import hashlib

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg


def bech32(raw, prefix=b"celestia"):
    alphabet = b"qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    number = int.from_bytes(raw)
    words = [number >> 5 * i & 31 for i in range(len(raw) * 8 // 5 - 1, -1, -1)]

    def polymod(values):
        check = 1
        for v in values:
            top = check >> 25
            check = (check & 0x1FFFFFF) << 5 ^ v
            for i, g in enumerate(
                (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
            ):
                check ^= g if top >> i & 1 else 0
        return check

    head = [c >> 5 for c in prefix] + [0] + [c & 31 for c in prefix]
    check = polymod(head + words + [0] * 6) ^ 1
    words += [check >> 5 * (5 - i) & 31 for i in range(6)]
    return prefix + b"1" + bytes(alphabet[w] for w in words)


def scenario(a, b, keys, tx, legacy):
    coin = msg(1, b"utia") + msg(2, b"7")
    items = []
    for name in (b"fibre", b"mint"):
        to = bech32(hashlib.sha256(name).digest()[:20])
        grant = any_msg(
            b"/cosmos.authz.v1beta1.GenericAuthorization",
            msg(1, b"/cosmos.bank.v1beta1.MsgSend"),
        )
        basic = any_msg(b"/cosmos.feegrant.v1beta1.BasicAllowance", b"")
        for url, body in (
            (b"distribution.v1beta1.MsgSetWithdrawAddress", msg(1, a) + msg(2, to)),
            (
                b"feegrant.v1beta1.MsgGrantAllowance",
                msg(1, a) + msg(2, to) + msg(3, basic),
            ),
            (b"authz.v1beta1.MsgGrant", msg(1, b) + msg(2, to) + msg(3, msg(1, grant))),
            (b"bank.v1beta1.MsgSend", msg(1, a) + msg(2, to) + msg(3, coin)),
            (
                b"bank.v1beta1.MsgMultiSend",
                msg(1, msg(1, a) + msg(2, coin)) + msg(2, msg(1, to) + msg(2, coin)),
            ),
        ):
            items.append(
                (
                    b"MsgGrant" in url and b"authz" in url,
                    any_msg(b"/cosmos." + url, body),
                )
            )
    sequence = [0, 0]
    blocks = []
    for who, item in items:
        blocks.append([tx(int(who), sequence[who], item)])
        sequence[who] += 1
    return blocks, None, lambda h: []


if __name__ == "__main__":
    for v in (9, 10, 11):
        net = "v9-empty" if v == 9 else "empty"
        compare(net, scenario, recorded="fibre-address", version=v)
