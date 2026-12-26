"""Sign for solo machine clients with odd keys, bit arrays and encodings.

Anyone can create such a client. Go reads its signatures with gogoproto and
checks threshold keys with fewer rules than for the signers of a transaction.
"""

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, utils
from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg

SOLO = b"/ibc.lightclients.solomachine.v3."
CLIENT = b"/ibc.core.client.v1.Msg"
KEYS = b"/cosmos.crypto."
SECP = ec.derive_private_key(77, ec.SECP256K1())
R1 = ec.derive_private_key(78, ec.SECP256R1())
ED = ed25519.Ed25519PrivateKey.from_private_bytes(bytes(range(32)))
TIME = 1_900_000_000_000_000_000
# A varint of ten bytes with bits that do not fit.
WIDE = bytes([0x80]) * 9 + b"\x7e"


def wide(field, kind, n, rest=b""):
    """Write a tag and a number whose excess bits Go drops."""
    tag = field << 3 | kind
    encoded = [n >> 7 * i & 127 | 128 for i in range(9)] + [n >> 63 | 0x7E]
    return bytes([tag]) + bytes(encoded) + rest


def key(node):
    if isinstance(node, tuple):
        need, nodes = node
        body = (num(1, need) if need else b"") + b"".join(msg(2, key(n)) for n in nodes)
        return any_msg(KEYS + b"multisig.LegacyAminoPubKey", body)
    if isinstance(node, bytes):
        return node
    if isinstance(node, ed25519.Ed25519PrivateKey):
        return any_msg(
            KEYS + b"ed25519.PubKey", msg(1, node.public_key().public_bytes_raw())
        )
    n = node.public_key().public_numbers()
    raw = bytes([2 + n.y % 2]) + n.x.to_bytes(32, "big")
    name = b"secp256k1" if node.curve.name == "secp256k1" else b"secp256r1"
    return any_msg(KEYS + name + b".PubKey", msg(1, raw))


def raw_signature(node, doc):
    if isinstance(node, ed25519.Ed25519PrivateKey):
        return node.sign(doc)
    der = node.sign(doc, ec.ECDSA(hashes.SHA256(), deterministic_signing=True))
    r, s = utils.decode_dss_signature(der)
    order = 2**256 - 432420386565659656852420866394968145599
    if node.curve.name != "secp256k1":
        order = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
    return r.to_bytes(32, "big") + min(s, order - s).to_bytes(32, "big")


def single(node):
    return lambda doc: msg(1, num(1, 1) + msg(2, raw_signature(node, doc)))


def multi(extra, elems, *parts):
    def build(doc):
        bits = (num(1, extra) if extra else b"") + msg(2, elems)
        return msg(2, msg(1, bits) + b"".join(msg(2, p(doc)) for p in parts))

    return build


def fixed(raw):
    return lambda doc: raw


PAIR = (2, [SECP, ED])
ONE = (1, [SECP, ED])
BOTH = [single(SECP), single(ED)]


def deep(node, depth):
    for _ in range(depth):
        node = (1, [node])
    return node


def deep_signature(build, depth):
    for _ in range(depth):
        build = multi(1, b"\x80", build)
    return build


CASES = [
    # Single keys.
    (SECP, single(SECP)),
    (ED, single(ED)),
    (R1, single(R1)),
    (SECP, single(ED)),
    (SECP, multi(2, b"\xc0", *BOTH)),
    (SECP, fixed(b"")),
    (SECP, fixed(b"\x08\x01")),
    (SECP, fixed(msg(3, b"x"))),
    (SECP, fixed(msg(1, b""))),
    (SECP, fixed(b"\x0a\x05ab")),
    (SECP, fixed(b"\x0c")),
    (SECP, fixed(b"\x00")),
    (SECP, fixed(num(1, 1))),
    (SECP, fixed(b"\x1b")),
    (SECP, fixed(b"\x1f\x01")),
    (SECP, fixed(b"\xff" * 11)),
    (SECP, fixed(b"\x0a" + b"\xff" * 9 + b"\x01")),
    # The last member of the oneof counts.
    (SECP, lambda d: multi(2, b"\xc0")(d) + single(SECP)(d)),
    (SECP, lambda d: single(SECP)(d) + multi(2, b"\xc0")(d)),
    (SECP, lambda d: single(SECP)(d) + msg(1, num(1, 1))),
    (SECP, lambda d: msg(1, num(1, 1)) + single(SECP)(d)),
    # Encodings that only gogoproto accepts.
    (SECP, lambda d: wide(3, 0, 5) + single(SECP)(d)),
    (SECP, lambda d: msg(1, wide(1, 0, 1) + msg(2, raw_signature(SECP, d)))),
    (SECP, lambda d: b"\x0a" + wide(0, 0, 68)[1:] + single(SECP)(d)[2:]),
    (SECP, lambda d: b"\x1b\x00\x05\x23\x24\x1c" + single(SECP)(d)),
    # Threshold keys.
    (PAIR, multi(2, b"\xc0", *BOTH)),
    (PAIR, single(SECP)),
    (PAIR, multi(2, b"\xc0", BOTH[1], BOTH[0])),
    (PAIR, multi(2, b"\xc0", BOTH[0])),
    (PAIR, multi(2, b"\x80", *BOTH)),
    (PAIR, multi(2, b"\xc0\x00", *BOTH)),
    (PAIR, multi(10, b"\xc0", *BOTH)),
    (PAIR, multi(2, b"\xff", *BOTH)),
    (PAIR, multi(2 + 2**32, b"\xc0", *BOTH)),
    (PAIR, fixed(msg(2, b""))),
    (ONE, multi(2, b"\x80", *BOTH)),
    (ONE, multi(2, b"\x40", BOTH[1])),
    (ONE, multi(2, b"\xc0", BOTH[0])),
    (ONE, multi(2, b"\x80", BOTH[0], fixed(b""))),
    (ONE, multi(2, b"\x80", BOTH[0], multi(2, b"\xc0", fixed(b"")))),
    (ONE, multi(2, b"\x80", BOTH[0], multi(0, b""))),
    (ONE, multi(2, b"\x80", multi(1, b"\x80", BOTH[0]))),
    ((0, [SECP, ED]), multi(2, b"\x00")),
    ((3, [SECP, ED]), multi(2, b"\xc0", *BOTH)),
    ((0, []), multi(0, b"")),
    ((0, []), fixed(msg(2, b""))),
    ((0, []), multi(8, b"")),
    ((1, [SECP]), multi(9, b"", BOTH[0])),
    ((1, [SECP] * 12), multi(20, b"\x80", BOTH[0])),
    ((1, [SECP] * 12), multi(4, b"\x00\x10", BOTH[0])),
    ((1, [PAIR, SECP]), multi(2, b"\x80", multi(2, b"\xc0", *BOTH))),
    ((1, [PAIR, SECP]), multi(2, b"\x80", BOTH[0])),
    (deep(SECP, 3), deep_signature(BOTH[0], 3)),
    (deep(SECP, 7), deep_signature(BOTH[0], 7)),
    (deep(SECP, 8), deep_signature(BOTH[0], 8)),
    (deep(SECP, 9), deep_signature(BOTH[0], 9)),
    (deep(SECP, 10), deep_signature(BOTH[0], 10)),
    # Keys of a wrong size.
    (any_msg(KEYS + b"secp256k1.PubKey", msg(1, b"short")), single(SECP)),
    (any_msg(KEYS + b"secp256k1.PubKey", msg(1, b"\x05" + b"a" * 32)), single(SECP)),
    (any_msg(KEYS + b"ed25519.PubKey", msg(1, b"short")), single(ED)),
    (any_msg(KEYS + b"secp256k1.PubKey", b""), single(SECP)),
    (any_msg(KEYS + b"secp256k1.PubKey", msg(1, b"")), single(SECP)),
    (any_msg(KEYS + b"multisig.LegacyAminoPubKey", b""), multi(0, b"")),
    (
        (1, [any_msg(KEYS + b"secp256k1.PubKey", msg(1, b"x"))]),
        multi(1, b"\x80", BOTH[0]),
    ),
    # Go cannot encode this key, so its message panics.
    ((1, [R1]), multi(1, b"\x80", single(R1))),
]
# Keys that a transaction cannot hold: too deep, empty or not for amino.
BAD = [deep(SECP, n) for n in (8, 9, 10)] + [CASES[i][0] for i in (60, 61, 64)]


def state(node, seq=1, time=1):
    cons = msg(1, key(node)) + msg(2, b"tester") + num(3, time)
    client = num(1, seq) + msg(3, cons)
    return any_msg(SOLO + b"ClientState", client), any_msg(
        SOLO + b"ConsensusState", cons
    )


def create(signer, node, **kwargs):
    client, cons = state(node, **kwargs)
    return any_msg(
        CLIENT + b"CreateClient", msg(1, client) + msg(2, cons) + msg(3, signer)
    )


def document(path, data, seq=1, time=TIME):
    return num(1, seq) + num(2, time) + msg(3, b"tester") + msg(4, path) + msg(5, data)


def update(signer, i, kind, body):
    body = msg(1, b"06-solomachine-%d" % i) + msg(2, any_msg(SOLO + kind, body))
    return any_msg(CLIENT + b"UpdateClient", body + msg(3, signer))


def header(signer, i, build, new=SECP, seq=1):
    data = msg(1, key(new)) + msg(2, b"next")
    sig = build(document(b"solomachine:header", data, seq))
    return update(
        signer,
        i,
        b"Header",
        num(1, TIME) + msg(2, sig) + msg(3, key(new)) + msg(4, b"next"),
    )


PATH = msg(1, b"ibc") + msg(1, b"x")


def evidence(signer, i, build, path=PATH):
    parts = b""
    for tag, data in ((2, b"one"), (3, b"two")):
        # Go refuses two equal signatures here. It skips an unknown number.
        sig = num(9, tag) + build(document(path, data))
        parts += msg(tag, msg(1, sig) + msg(2, path) + msg(3, data) + num(4, TIME))
    return update(signer, i, b"Misbehaviour", num(1, 1) + parts)


def chunks(items, size=20):
    return [items[i : i + size] for i in range(0, len(items), size)]


def numbered(sender, items, tx, refused):
    """Sign messages in order. A refused transaction does not use its number."""
    txs, sequence = [], 0
    for i, item in enumerate(items):
        txs.append(tx(sender, sequence, item))
        sequence += i not in refused
    return chunks(txs)


def scenario(kind):
    def build(a, b, keys, tx, legacy):
        nodes = [node for node, _ in CASES]
        clients = [create(a, node) for node in nodes]
        refused = [i for i, node in enumerate(nodes) if node in BAD]
        # Each client uses one number, also the refused ones.
        valid = [case for case in CASES if case[0] not in BAD]
        if kind == "headers":
            items = [header(b, i, sig) for i, (_, sig) in enumerate(valid)]
            late = [i for i, (_, sig) in enumerate(valid) if not sig(b"")]
        elif kind == "evidence":
            items = [evidence(b, i, sig) for i, (_, sig) in enumerate(valid)]
            late = []
        else:
            # Rotate to each key, at the end of the sequence.
            clients = [
                create(a, SECP, seq=1 if i else 2**64 - 1) for i in range(len(nodes))
            ]
            items = [
                header(b, i, single(SECP), node, 1 if i else 2**64 - 1)
                for i, node in enumerate(nodes)
            ]
            late, refused = refused, []
            items += [
                evidence(b, i + 1, single(SECP), path)
                for i, path in enumerate((b"\x00", wide(3, 0, 1), b"\x0a\x05", b"path"))
            ]
        blocks = [*numbered(0, clients, tx, refused), *numbered(1, items, tx, late)]
        return blocks, None, lambda h: []

    return build


if __name__ == "__main__":
    for version in (9, 10, 11):
        net = "v9-empty" if version == 9 else "empty"
        for kind in ("headers", "evidence", "rotations"):
            compare(net, scenario(kind), recorded=f"solo-{kind}", version=version)
