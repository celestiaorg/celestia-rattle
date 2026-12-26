"""Threshold keys with unusual members, thresholds and bit arrays.

Go checks only the keys that a transaction selects. A member can also be an
uncompressed key, or a key of a wrong length that never signs.
"""

import hashlib

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from multisig_depth import CHAIN
from protocol import frame, msg, num
from signed_check import bech32, public
from signed_scenario import compare
from signer_keys import signature
from test_bank import send

KEY = ec.derive_private_key(77, ec.SECP256K1())
GOOD = public(KEY)
LONG = KEY.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
ODD = LONG[-1] & 1
SECP = b"/cosmos.crypto.secp256k1.PubKey", bytes.fromhex("eb5ae987")
ED = b"/cosmos.crypto.ed25519.PubKey", bytes.fromhex("1624de64")
MULTI = b"/cosmos.crypto.multisig.LegacyAminoPubKey"


def member(raw, kind=SECP, value=None):
    """Return the Any and the Amino encoding of a single key."""
    value = msg(1, raw) if value is None else value
    return msg(1, kind[0]) + msg(2, value), kind[1] + frame(raw)


def group(threshold, members):
    value = num(1, threshold) + b"".join(msg(2, m[0]) for m in members)
    amino = num(1, threshold % 2**32) + b"".join(msg(2, m[1]) for m in members)
    return msg(1, MULTI) + msg(2, value), bytes.fromhex("22c1f7e2") + amino


def select(bits, extra, *modes):
    return msg(2, msg(1, num(1, extra) + msg(2, bytes(bits))) + b"".join(modes))


ONE = msg(2, msg(1, num(1, 1)))
A = member(GOOD)
SIGN = object()


def pad(size):
    """Return a member that makes the address of a case unique."""
    return member(b"\2" * size)


def cases():
    """Return the key, the mode and the signatures of each account."""
    first = select([0x80], 2, ONE), [SIGN]
    for bad in (b"", GOOD[1:], GOOD + b"\0", LONG[:64], bytes(33)):
        yield group(1, [A, member(bad)]), *first
        yield group(1, [member(bad), A]), *first
    yield group(1, [A, member(b"", ED)]), *first
    yield group(1, [A, member(bytes(31), ED)]), *first
    yield group(1, [A, group(7, [])]), *first
    for long in (LONG, bytes([6 + ODD]) + LONG[1:], bytes([7 - ODD]) + LONG[1:]):
        yield group(1, [member(long), A]), *first
    # The sender chose another encoding of the same key.
    yield group(1, [member(GOOD, value=msg(1, b"x") + msg(1, GOOD)), A]), *first
    yield group(1, [A, member(b"", value=msg(1))]), *first
    for threshold in (0, 2, 3, 2**32, 2**32 + 1):
        yield group(threshold, [A, pad(threshold % 99 + 9)]), *first
    # Thresholds of zero.
    yield group(0, [A, pad(1)]), select([0], 2), []
    yield group(0, []), select([], 8), []
    yield group(0, []), select([], 0), []
    # One signature more than the bits select.
    yield group(1, [A, pad(2)]), select([0x80], 2, ONE, ONE), [SIGN, b"x"]
    yield group(1, [A, pad(3)]), select([0x80], 2, ONE, ONE, ONE), [SIGN, b"x", b"x"]
    yield group(1, [A, pad(4)]), select([0xBF], 2, ONE), [SIGN]
    for extra in (0, 8, 16):
        yield group(1, [A] * 7 + [pad(extra + 200)]), select([0x80], extra, ONE), [SIGN]
    # Go keeps 32 bits of the size.
    for i, extra in enumerate((2**32, 2**32 + 2, 2**64 - 8)):
        yield group(1, [A, pad(150 + i)]), select([0x80], extra, ONE), [SIGN]


CASES = [*cases()]


def owner(case):
    return bech32(hashlib.sha256(case[0][1]).digest()[:20])


def configure(g, a, b):
    g["auth"]["params"]["tx_sig_limit"] = "20"
    base = g["auth"]["accounts"][-1]
    for i, case in enumerate(CASES, 4):
        addr = owner(case).decode()
        known = [x.get("address") for x in g["auth"]["accounts"]]
        account = dict(base, address=addr, account_number=str(i))
        if addr in known:
            continue
        g["auth"]["accounts"].append(account)
        coins = [{"denom": "utia", "amount": "1000000"}]
        g["bank"]["balances"].append({"address": addr, "coins": coins})
        supply = g["bank"]["supply"][1]
        supply["amount"] = str(int(supply["amount"]) + 1000000)


def scenario(a, b, keys, tx, legacy):
    owners = [owner(case) for case in CASES]

    def spend(i, seq, named=True):
        (key, _), mode, sigs = CASES[i]
        info = (msg(1, key) if named else b"") + msg(2, mode) + num(3, seq)
        fee = msg(1, msg(1, b"utia") + msg(2, b"10000")) + num(2, 200000)
        raw = msg(1, msg(1, send(owners[i], b, 1))) + msg(2, msg(1, info) + msg(2, fee))
        doc = raw + msg(3, CHAIN) + num(4, 4 + owners.index(owners[i]))
        parts = [signature(KEY, doc) if s is SIGN else s for s in sigs]
        return raw + msg(3, b"".join(msg(1, s) for s in parts))

    every = range(len(CASES))
    blocks = [[spend(i, seq) for i in every] for seq in (0, 1)]
    # Go needs the key again, although it is in the account.
    blocks.append([spend(i, 2, named) for i in (0, 2, 4) for named in (False, True)])
    return blocks, None, lambda h: []


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        compare(net, scenario, configure, recorded="multisig-odd", version=version)
