"""Announce validators with every recovery ID that go-ethereum can take.

App v9 has hyperlane-cosmos v1.1.0, which only subtracts 27. The binaries
that replay app v10 and v11 have v1.3.3, which accepts only 27 and 28.
"""

from Crypto.Hash import keccak

from protocol import msg
from signed_scenario import compare
from signed_warp import identifier, setup_warp

P = 2**256 - 2**32 - 977
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (
    0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
    0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
)


def digest(*parts):
    return keccak.new(data=b"".join(parts), digest_bits=256).digest()


def add(a, b):
    if a is None or b is None:
        return a or b
    if a[0] == b[0]:
        if (a[1] + b[1]) % P == 0:
            return None
        slope = 3 * a[0] * a[0] * pow(2 * a[1], -1, P)
    else:
        slope = (b[1] - a[1]) * pow(b[0] - a[0], -1, P)
    x = (slope * slope - a[0] - b[0]) % P
    return x, (slope * (a[0] - x) - a[1]) % P


def times(n, point):
    out = None
    while n:
        if n & 1:
            out = add(out, point)
        point = add(point, point)
        n >>= 1
    return out


def recover(h, r, s, ident):
    """Return the address for a signature that nobody needs a key for."""
    x = r + N * (ident >> 1)
    y = pow(x**3 + 7, (P + 1) // 4, P)
    if x >= P or y * y % P != (x**3 + 7) % P:
        return None
    y = y if y & 1 == ident & 1 else P - y
    inverse = pow(r, -1, N)
    z = int.from_bytes(h, "big")
    key = add(times(s * inverse % N, (x, y)), times(-z * inverse % N, G))
    raw = b"".join(v.to_bytes(32, "big") for v in key)
    return b"0x" + digest(raw)[12:].hex().encode()


def scenario(a, b, keys, tx, legacy):
    def call(name, data, who=a):
        return msg(1, b"/hyperlane." + name + b".v1.Msg" + data[0]) + msg(
            2, msg(1, who) + data[1]
        )

    setup, _, _, _, mailbox, _ = setup_warp(a, keys, identifier, call)
    kind = b"/hyperlane.core.interchain_security.v1.MsgAnnounceValidator"

    def announce(ident, high=False, raw=None):
        uri = b"s3://bucket/%d%d" % (ident, high)
        tag = digest(
            (5).to_bytes(4, "big"),
            bytes.fromhex(mailbox[2:].decode()),
            b"HYPERLANE_ANNOUNCEMENT",
        )
        h = digest(b"\x19Ethereum Signed Message:\n32", digest(tag, uri))
        s = N - 12345 if high else 12345
        r = next(r for r in range(2, 99) if recover(h, r, s, ident & 3))
        sig = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        sig += bytes([ident + 27 if raw is None else raw])
        body = msg(1, recover(h, r, s, ident & 3)) + msg(2, uri)
        body += msg(3, b"0x" + sig.hex().encode()) + msg(4, mailbox) + msg(5, a)
        return msg(1, kind) + msg(2, body)

    items = [announce(i, high) for high in (False, True) for i in range(4)]
    items += [announce(0, raw=raw) for raw in (0, 1, 26, 31, 32, 255)]
    cases = [[tx(0, 0, *setup)]]
    cases.append([tx(0, i, item) for i, item in enumerate(items, 1)])
    return cases, None, lambda h: []


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        compare(net, scenario, recorded="recovery-ids", version=version, logs=False)
