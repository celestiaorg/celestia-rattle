"""Sign with deep and wide threshold keys up to the SDK Any limits.

Go bounds a key tree only by the Any decoding limits and tx_sig_limit. SDK
v0.52.19 (app v11) also stops emitting signature events beyond depth four and
nests only the direct child signatures in an aggregate.
"""

import hashlib

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from protocol import msg, num
from signed_check import bech32
from signed_multisig import key_bytes
from signed_scenario import compare
from test_bank import send

GAS = 900000
CHAIN = b"rs-devnet-1"


def mode(node, chosen):
    if not isinstance(node, tuple):
        return msg(1, num(1, 1))
    children = node[1]
    bits = bytearray((len(children) + 7) // 8)
    for i in chosen:
        bits[i // 8] |= 128 >> (i % 8)
    rest = len(children) % 8
    array = (num(1, rest) if rest else b"") + msg(2, bytes(bits))
    return msg(
        2,
        msg(1, array) + b"".join(msg(2, mode(children[i], chosen[i])) for i in sorted(chosen)),
    )


def signature(node, chosen, doc):
    if isinstance(node, tuple):
        parts = [signature(node[1][i], chosen[i], doc) for i in sorted(chosen)]
        return b"".join(msg(1, s) for s in parts)
    der = node.sign(doc, ec.ECDSA(hashes.SHA256(), deterministic_signing=True))
    r, s = utils.decode_dss_signature(der)
    return r.to_bytes(32, "big") + min(s, node.curve.group_order - s).to_bytes(32, "big")


def chain(leaf, depth, width=1):
    """Nest threshold keys; each level can add single siblings."""
    node, chosen = leaf, None
    for _ in range(depth):
        node = (1, [*[leaf] * (width - 1), node])
        chosen = {width - 1: chosen}
    return node, chosen


def nodes():
    leaf = ec.derive_private_key(77, ec.SECP256K1())
    for depth in (1, 3, 4, 5, 6, 8, 9, 10, 11):
        yield chain(leaf, depth)
    yield chain(leaf, 5, 3)
    # Two signed levels beside each other show how aggregates nest.
    pair = (2, [leaf, leaf]), {0: None, 1: None}
    yield (2, [pair[0], leaf, pair[0]]), {0: pair[1], 2: pair[1]}
    for width in (9, 48, 97, 98, 99, 100, 101):
        yield (2, [leaf] * width), {1: None, width - 1: None}
    # Fifty keys in each half cross the limit only as a whole.
    for half in (48, 49, 50):
        inner = (1, [leaf] * half)
        yield (2, [inner, inner]), {0: {0: None}, 1: {half - 1: None}}


def owner(node):
    return bech32(hashlib.sha256(key_bytes(node)[1]).digest()[:20])


def configure(g, a, b):
    g["auth"]["params"]["tx_sig_limit"] = "1000"
    base = g["auth"]["accounts"][-1]
    for i, (node, _) in enumerate(nodes(), 4):
        addr = owner(node).decode()
        g["auth"]["accounts"].append(dict(base, address=addr, account_number=str(i)))
        coins = [{"denom": "utia", "amount": "1000000"}]
        g["bank"]["balances"].append({"address": addr, "coins": coins})
        supply = g["bank"]["supply"][1]
        supply["amount"] = str(int(supply["amount"]) + 1000000)


def scenario(a, b, keys, tx, legacy):
    txs = []
    for i, (node, chosen) in enumerate(nodes(), 4):
        info = msg(1, key_bytes(node)[0]) + msg(2, mode(node, chosen))
        fee = msg(1, msg(1, b"utia") + msg(2, b"10000")) + num(2, GAS)
        raw = msg(1, msg(1, send(owner(node), b, 1))) + msg(2, msg(1, info) + msg(2, fee))
        doc = raw + msg(3, CHAIN) + num(4, i)
        txs.append(raw + msg(3, signature(node, chosen, doc)))
    return [txs[:11], txs[11:]], None, lambda h: []


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        compare(net, scenario, configure, recorded="multisig-depth", version=version, logs=False)
