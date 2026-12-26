"""Sign blob transactions and transfers quickly, without a node."""

from base64 import b64encode
from functools import cache
from hashlib import new, sha256
from json import dumps, loads
from os import urandom
from urllib.request import Request, urlopen

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils

DIGITS = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
SHARE = 512


def uint(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes([*out, n])


def msg(tag, data):
    return uint(tag * 8 + 2) + uint(len(data)) + data


def num(tag, n):
    return uint(tag * 8) + uint(n) if n else b""


def bech32(raw, prefix="celestia"):
    bits = int.from_bytes(raw, "big")
    words = [bits >> 5 * i & 31 for i in reversed(range(32))]

    def polymod(values):
        c = 1
        for v in values:
            top = c >> 25
            c = (c & 0x1FFFFFF) << 5 ^ v
            for i, g in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)):
                if top >> i & 1:
                    c ^= g
        return c

    expanded = [ord(c) >> 5 for c in prefix] + [0] + [ord(c) & 31 for c in prefix]
    check = polymod(expanded + words + [0] * 6) ^ 1
    words += [check >> 5 * (5 - i) & 31 for i in range(6)]
    return prefix + "1" + "".join(DIGITS[w] for w in words)


def merkle(leaves):
    if len(leaves) == 1:
        return sha256(b"\0" + leaves[0]).digest()
    mid = 1 << (len(leaves) - 1).bit_length() - 1
    return sha256(b"\1" + merkle(leaves[:mid]) + merkle(leaves[mid:])).digest()


@cache
def blob(size, namespace):
    """A blob of random bytes, its commitment and its number of shares. Blobs of
    one size are equal, because the commitment takes most of the time."""
    data = urandom(size)
    shares = [namespace + b"\1" + size.to_bytes(4, "big") + data[:478]]
    shares += [namespace + b"\0" + data[i:i + 482] for i in range(478, size, 482)]
    shares[-1] = shares[-1].ljust(SHARE, b"\0")
    ns = namespace + namespace
    level = [ns + sha256(b"\0" + namespace + s).digest() for s in shares]
    width, side = 1, 1
    while side * side < len(shares):
        side *= 2
    while width < -(-len(shares) // 64) and width < side:
        width *= 2
    roots, start = [], 0
    while start < len(level):
        while width > len(level) - start:
            width //= 2
        nodes = level[start:start + width]
        start += width
        while len(nodes) > 1:
            pairs = zip(nodes[::2], nodes[1::2])
            nodes = [ns + sha256(b"\1" + a + b).digest() for a, b in pairs]
        roots.append(nodes[0])
    return data, merkle(roots), len(shares)


class Account:
    def __init__(self, seed, chain):
        self.key = ec.derive_private_key(int.from_bytes(sha256(seed).digest(), "big") >> 1,
                                         ec.SECP256K1())
        self.public = self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.CompressedPoint)
        self.address = bech32(new("ripemd160", sha256(self.public).digest()).digest())
        self.chain, self.number, self.sequence = chain.encode(), None, 0

    def sign(self, message, gas):
        body = msg(1, message)
        key = msg(1, b"/cosmos.crypto.secp256k1.PubKey") + msg(2, msg(1, self.public))
        signer = msg(1, key) + msg(2, msg(1, num(1, 1))) + num(3, self.sequence)
        coin = msg(1, b"utia") + msg(2, str(gas // 200 + 1).encode())
        auth = msg(1, signer) + msg(2, msg(1, coin) + num(2, gas))
        doc = msg(1, body) + msg(2, auth) + msg(3, self.chain) + num(4, self.number)
        r, s = utils.decode_dss_signature(self.key.sign(doc, ec.ECDSA(hashes.SHA256())))
        s = min(s, self.key.curve.group_order - s)
        self.sequence += 1
        signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        return msg(1, body) + msg(2, auth) + msg(3, signature)

    def transfer(self, amount=1):
        address = self.address.encode()
        coin = msg(1, b"utia") + msg(2, str(amount).encode())
        body = msg(1, address) + msg(2, address) + msg(3, coin)
        return self.sign(msg(1, b"/cosmos.bank.v1beta1.MsgSend") + msg(2, body), 120_000)

    def blobs(self, *sizes):
        namespace = bytes(19) + sha256(self.public).digest()[:10]
        made = [blob(size, namespace) for size in sizes]
        body = msg(1, self.address.encode()) + b"".join(msg(2, namespace) for _ in sizes)
        body += msg(3, b"".join(map(uint, sizes)))
        body += b"".join(msg(4, commitment) for _, commitment, _ in made)
        body += msg(8, bytes(len(sizes)))
        gas = 100_000 + sum(4096 * n + 1000 for _, _, n in made)
        gas += 12 * len(body)
        tx = self.sign(msg(1, b"/celestia.blob.v1.MsgPayForBlobs") + msg(2, body), gas)
        items = b"".join(msg(2, msg(1, namespace[1:]) + msg(2, data)) for data, _, _ in made)
        return msg(1, tx) + items + msg(3, b"BLOB")


def fund(genesis, accounts, amount=10**12):
    """Add the accounts to a genesis document."""
    state = genesis["app_state"]
    known = state["auth"]["accounts"]
    for account in accounts:
        account.number = len(known)
        known.append({"@type": "/cosmos.auth.v1beta1.BaseAccount", "address": account.address,
                      "pub_key": None, "account_number": str(account.number), "sequence": "0"})
        coins = [{"denom": "utia", "amount": str(amount)}]
        state["bank"]["balances"].append({"address": account.address, "coins": coins})
    supply = state["bank"]["supply"][0]
    supply["amount"] = str(int(supply["amount"]) + amount * len(accounts))


def submit(address, tx, seconds=60):
    """Send a transaction to an RPC server, and return the result of CheckTx."""
    body = dumps(dict(jsonrpc="2.0", id=1, method="broadcast_tx_sync",
                      params=dict(tx=b64encode(tx).decode()))).encode()
    request = Request(f"http://{address}", body, {"Content-Type": "application/json"})
    with urlopen(request, timeout=seconds) as reply:
        return loads(reply.read())
