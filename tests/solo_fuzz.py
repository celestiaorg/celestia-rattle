"""Solo machine clients with random keys and signatures, compared with Go.

One block creates clients that hold nested multisig, secp256k1, secp256r1 and
ed25519 keys, some of them broken. The next one sends headers, evidence and
connection proofs with valid, damaged and loosely encoded signatures.

To search beyond the fixtures, build the Go oracles (see go_vectors.py) and run
GO_ORACLES=<dir> python3 tests/solo_fuzz.py <seed>
"""

import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import go_vectors
import message_fuzz
from commit_vectors import exe
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from ica_wire import unusual
from protocol import fields, frame, frames, msg, num
from signed_check import address, sign
from signed_redelegation import history
from signed_spend import any_msg

SOLO = b"/ibc.lightclients.solomachine.v3."
MULTI = b"/cosmos.crypto.multisig.LegacyAminoPubKey"
UPDATE = b"/ibc.core.client.v1.MsgUpdateClient"
CURVES = {
    "secp256k1": ec.SECP256K1(),
    "secp256r1": ec.SECP256R1(),
}
ORDERS = {
    "secp256k1": 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141,
    "secp256r1": 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551,
}


def optional(n, data):
    return msg(n, data) if data else b""


class Key:
    """A random key tree that can sign, and can also sign badly."""

    def __init__(self, r, depth=0):
        self.r = r
        kinds = ["secp256k1"] * 7 + ["ed25519"] * 4 + ["secp256r1"] * 2 + ["multi"] * 7
        self.kind = r.choice(kinds if depth < 3 else ["secp256k1", "ed25519"])
        if self.kind == "multi":
            n = r.choice([0, 1, 1, 2, 2, 3, 9])
            self.members = [Key(r, depth + 1) for _ in range(n)]
            self.threshold = r.choice([1, 1, 1, n, n, 0, n + 1])
            return
        if self.kind == "ed25519":
            self.key = Ed25519PrivateKey.from_private_bytes(r.randbytes(32))
            self.raw = self.key.public_key().public_bytes_raw()
        else:
            self.key = ec.derive_private_key(r.randrange(1, 2**40), CURVES[self.kind])
            point = self.key.public_key().public_numbers()
            x, y = point.x.to_bytes(32), point.y.to_bytes(32)
            self.raw = bytes([2 + y[31] % 2]) + x
            if self.kind == "secp256k1" and r.random() < 0.15:
                self.raw = bytes([r.choice([4, 6, 7])]) + x + y
        if r.random() < 0.06:
            raw = self.raw
            broken = b"", raw[:-1], raw + b"\0", b"\5" + raw[1:], b"\7" + raw[1:]
            self.raw = r.choice(broken)

    def any(self):
        if self.kind == "multi":
            members = b"".join(msg(2, k.any()) for k in self.members)
            return any_msg(MULTI, num(1, self.threshold) + members)
        return any_msg(
            b"/cosmos.crypto.%s.PubKey" % self.kind.encode(), msg(1, self.raw)
        )

    def sign(self, doc, bad=0.1):
        """Return a SignatureDescriptor.Data."""
        r = self.r
        if self.kind == "multi":
            return self.sign_multi(doc, bad)
        if self.kind == "ed25519":
            signature = self.key.sign(doc)
        else:
            rule = ec.ECDSA(hashes.SHA256(), deterministic_signing=True)
            a, b = decode_dss_signature(self.key.sign(doc, rule))
            n = ORDERS[self.kind]
            if b > n // 2 and r.random() > 0.03:
                b = n - b
            signature = a.to_bytes(32) + b.to_bytes(32)
        if r.random() < bad:
            nested = msg(2, msg(1, msg(2, signature)))
            return r.choice(
                [
                    msg(1, num(1, 1) + msg(2, signature[:-1])),
                    msg(1, num(1, 1) + msg(2, bytes(64))),
                    b"",
                    msg(1),
                    msg(2, msg(1, num(1, 1) + msg(2, b"\x80")) + nested),
                    msg(2) + msg(1, num(1, 2**31) + msg(2, signature)),
                ]
            )
        return msg(1, num(1, r.choice([1, 1, 127, 0])) + msg(2, signature))

    def sign_multi(self, doc, bad):
        r = self.r
        n = len(self.members)
        chosen = [r.random() < 0.7 for _ in range(n)]
        if sum(chosen) < self.threshold:
            chosen = [True] * n
        bits = bytearray((n + 7) // 8)
        for i, on in enumerate(chosen):
            bits[i // 8] |= on << 7 - i % 8
        extra = n % 8
        parts = [
            k.sign(doc, bad / 2)
            for k, on in zip(self.members, chosen, strict=True)
            if on
        ]
        if r.random() < bad:
            match r.randrange(7):
                case 0:
                    extra = r.choice([0, 8, 9, 16, 2**32 - 1])
                case 1:
                    parts = parts[:-1]
                case 2:
                    parts += parts[:1] or [b""]
                case 3:
                    bits += b"\xff"
                case 4:
                    bits.clear()
                case 5:
                    bits = bytearray(b"\xff" * len(bits))
                case 6:
                    return msg(1, num(1, 1) + msg(2, b"x" * 64))
        body = b"".join(msg(2, v) for v in parts)
        if r.random() > bad / 4:
            body = msg(1, num(1, extra) + optional(2, bytes(bits))) + body
        return msg(2, body)


class Client:
    def __init__(self, r):
        self.r = r
        self.key = Key(r)
        self.sequence = r.choice([1, 1, 5, 2**63 - 1, 2**64 - 1, 2**64 - 1])
        self.time = r.choice([1, 100, 1700000000])
        self.diversifier = r.choice([b"", b"d", b"\xff", b" x"])
        extra = msg(3, b"ext") if r.random() < 0.05 else b""
        self.consensus = msg(1, self.key.any() + extra) + optional(2, self.diversifier)
        self.consensus += num(3, self.time)
        frozen = num(2, 1) if r.random() < 0.03 else b""
        self.state = num(1, self.sequence) + frozen + msg(3, self.consensus)

    def signature(self, sequence, time, path, data):
        doc = num(1, sequence) + num(2, time) + optional(3, self.diversifier)
        raw = self.key.sign(doc + optional(4, path) + optional(5, data))
        return unusual(self.r, raw) if self.r.random() < 0.2 else raw

    def update(self, name, user):
        r = self.r
        time = self.time + r.choice([0, 1, 5]) if r.random() < 0.93 else self.time - 1
        x = r.random()
        if x < 0.45:
            key = Key(r).any()
            diversifier = r.choice([b"", b"n", b"n2"])
            data = msg(1, key) + optional(2, diversifier)
            signature = self.signature(self.sequence, time, b"solomachine:header", data)
            header = num(1, time) + msg(2, signature) + msg(3, key)
            item = any_msg(SOLO + b"Header", header + optional(4, diversifier))
            return any_msg(UPDATE, msg(1, name) + msg(2, item) + msg(3, user))
        if x < 0.7:
            sequence = r.choice([self.sequence, 1, 7])
            evidence = num(1, sequence)
            for i in range(2):
                parts = msg(1, b"a") + msg(1, b"b%d" % i)
                path = r.choice([parts, b"", b"\x0b\x0c", b"zz", msg(1, b"a")])
                data = r.choice([b"x%d" % i, b"y", b""])
                signature = self.signature(sequence, time, path, data)
                part = msg(1, signature) + optional(2, path) + optional(3, data)
                evidence += msg(2 + i, part + num(4, time))
            item = any_msg(SOLO + b"Misbehaviour", evidence)
            return any_msg(UPDATE, msg(1, name) + msg(2, item) + msg(3, user))
        other = b"counterparty"
        prefix = msg(1, b"ibc")
        orders = msg(2, b"ORDER_ORDERED") + msg(2, b"ORDER_UNORDERED")
        rule = msg(1, b"1") + orders
        value = msg(1, other) + msg(2, rule) + num(3, 1)
        value += msg(4, msg(1, name) + msg(3, prefix))
        signature = self.signature(
            self.sequence, time, b"connections/connection-7", value
        )
        proof = (msg(1, signature) if r.random() < 0.96 else b"") + num(2, time)
        if r.random() < 0.2:
            proof = unusual(r, proof)
        peer = msg(1, other) + msg(2, b"connection-7") + msg(3, prefix)
        body = msg(1, name) + msg(4, peer) + msg(6, rule) + msg(7, num(2, 1))
        body += msg(8, proof) + msg(12, user)
        return any_msg(b"/ibc.core.connection.v1.MsgConnectionOpenTry", body)


def scenario(seed, version, count=60):
    total = 2 * count + 2
    first, _ = message_fuzz.scenario(1, version, total - 2, "MsgSend$")
    records = history("v9-empty" if version == 9 else "empty")
    chain = dict(fields(next(fields(first[0]))[1]))[2]
    keys = [ec.derive_private_key(1000 + i, ec.SECP256K1()) for i in range(total)]
    users = [address(k) for k in keys]
    r = random.Random(seed * 10 + version)

    def tx(i, item):
        return sign(
            keys[i],
            users[i],
            seq=0,
            account=2 + i,
            chain=chain,
            messages=[item],
            gas=1500000,
            fee_amount=10000,
        )

    def block(h, txs):
        header = next(fields(records[2 * h + 1]))[1]
        return [msg(20, b"".join(msg(1, t) for t in txs) + header), msg(11)]

    clients = [Client(r) for _ in range(count)]
    made = []
    for i, c in enumerate(clients, 2):
        state = any_msg(SOLO + b"ClientState", c.state)
        cons = any_msg(SOLO + b"ConsensusState", c.consensus)
        body = msg(1, state) + msg(2, cons) + msg(3, users[i])
        made.append(tx(i, any_msg(b"/ibc.core.client.v1.MsgCreateClient", body)))
    requests = [first[0], *block(0, []), *block(1, made)]
    # The names depend on the clients that the chain accepts. A wrong choice of
    # the port changes the requests, and with them the digest of the input.
    raw = b"".join(map(frame, requests))
    out = [*frames(subprocess.check_output([exe, "abci-signed"], input=raw))]
    results = [v for k, v in fields(next(fields(out[3]))[1]) if k == 2]
    sent = []
    for i, (c, result) in enumerate(zip(clients, results, strict=True), count + 2):
        name = re.search(rb"06-solomachine-\d+", result)
        if name and not dict(fields(result)).get(1):
            sent.append(tx(i, c.update(name[0], users[i])))
    return requests + block(2, sent) + block(3, [])


if __name__ == "__main__":
    for v in (9, 10, 11):
        if len(sys.argv) > 1:
            with tempfile.TemporaryDirectory() as path:
                go_vectors.RECORDS = Path(path)
                go_vectors.check("solo", v, scenario(int(sys.argv[1]), v))
        else:
            go_vectors.check("solo-fuzz", v, scenario(3, v))
