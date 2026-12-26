"""Validators that ask for a consensus key of another type or length."""

from fresh_signers import run
from protocol import msg, num
from signed_rewards import operator
from signed_spend import any_msg, coin

KEYS = b"/cosmos.crypto."
MULTI = KEYS + b"multisig.LegacyAminoPubKey"
ED = any_msg(KEYS + b"ed25519.PubKey", msg(1, bytes(range(32))))
POINT = bytes.fromhex(
    "036b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296"
)


def group(*members):
    return any_msg(MULTI, num(1, 1) + b"".join(msg(2, m) for m in members))


def deep(n):
    return group(deep(n - 1)) if n else ED


def create(key):
    def build(user, other):
        part = lambda i, n: msg(i, str(n).encode())
        rates = part(1, 10**17) + part(2, 2 * 10**17) + part(3, 10**16)
        body = msg(1, msg(1, b"name")) + msg(2, rates) + msg(3, b"1")
        body += msg(5, operator(user)) + (b"" if key is None else msg(6, key))
        url = b"/cosmos.staking.v1beta1.MsgCreateValidator"
        return any_msg(url, body + msg(7, coin(100000)))

    return build, {}


if __name__ == "__main__":
    p256 = any_msg(KEYS + b"secp256r1.PubKey", msg(1, POINT))
    keys = [
        ED,
        group(ED),
        p256,
        any_msg(KEYS + b"secp256k1.PubKey", msg(1, b"\2" + bytes(32))),
        any_msg(KEYS + b"secp256k1.PubKey", msg(1, bytes(32))),
        any_msg(KEYS + b"ed25519.PubKey", msg(1, bytes(31))),
        any_msg(KEYS + b"ed25519.PubKey", b""),
        b"",
        None,
        any_msg(MULTI, b""),
        group(ED, p256),
        *map(deep, range(2, 12)),
        ED,
    ]
    run("validator-keys", [[create(k) for k in keys]])
