"""Compare ICS-23 verification under arbitrary proof specs with ibc-go.

The client creator chooses the proof specs. Mainnet has clients with sparse
Merkle and Jellyfish specs, and with one or three chained proofs. The cases
come from a fixed seed. The fixture holds only what Go answered.
"""

import gzip
import hashlib
import json
import os
import random
import subprocess

from commit_vectors import exe
from protocol import HERE, frame, msg, num
from test_state import uint as varint

FIXTURE = HERE / "fixtures/ics23-specs.json.gz"
CASES = 4000
HASHES = {
    1: lambda b: hashlib.sha256(b).digest(),
    2: lambda b: hashlib.sha512(b).digest(),
    7: lambda b: hashlib.blake2b(b).digest(),
    8: lambda b: hashlib.blake2s(b).digest(),
}
# leaf (hash, key hash, value hash, length, prefix), then the inner order,
# child size, prefix limits, empty child and hash, then depths and pre-hash.
KNOWN = [
    ((1, 0, 1, 1, b"\0"), ([0, 1], 33, 4, 12, b"", 1), 0, 0, 0),
    ((1, 0, 1, 1, b"\0"), ([0, 1], 32, 1, 1, b"", 1), 0, 0, 0),
    ((1, 1, 1, 0, b"\0"), ([0, 1], 32, 1, 1, bytes(32), 1), 256, 0, 1),
    ((1, 1, 1, 0, b"JMT::LeafNode"), ([0, 1], 32, 16, 16, b"SPARSE_MERKLE_PLACEHOLDER_HASH__", 1), 64, 0, 1),
    ((1, 1, 1, 0, b"\0"), ([0, 1, 2, 3], 32, 1, 1, bytes(32), 1), 128, 1, 1),
]


def signed(tag, n):
    return num(tag, n % 2**64)


def leaf_op(leaf):
    h, k, v, n, prefix = leaf
    return signed(1, h) + signed(2, k) + signed(3, v) + signed(4, n) + msg(5, prefix)


def spec_bytes(spec):
    leaf, inner, top, low, prehash = spec
    out = b"" if leaf is None else msg(1, leaf_op(leaf))
    if inner is not None:
        order, size, a, b, empty, h = inner
        packed = b"".join(varint(n % 2**64) for n in order)
        body = (msg(1, packed) if order else b"") + signed(2, size) + signed(3, a)
        out += msg(2, body + signed(4, b) + msg(5, empty) + signed(6, h))
    return out + signed(3, top) + signed(4, low) + num(5, prehash)


def digest(op, data):
    return HASHES.get(op, HASHES[1])(data) if op else data


def sized(op, data):
    n = len(data)
    return {
        1: varint(n),
        3: (n % 2**32).to_bytes(4, "big"),
        4: (n % 2**32).to_bytes(4, "little"),
        5: n.to_bytes(8, "big"),
        6: n.to_bytes(8, "little"),
    }.get(op, b"") + data


class Maker:
    def __init__(self, seed):
        self.r = random.Random(seed)

    def odd(self, chance):
        return self.r.random() < chance

    def spec(self):
        r = self.r
        spec = r.choice(KNOWN)
        if self.odd(0.45):
            leaf = [r.choice([1, 1, 2, 7, 8]), r.choice([0, 0, 1, 2]), r.choice([0, 1, 8])]
            leaf += [r.choice([0, 0, 1, 3, 4, 5, 6, 7, 8]), r.choice([b"\0", b"", b"leaf"])]
            count = r.choice([1, 2, 2, 2, 3, 4])
            order = list(range(count))
            r.shuffle(order)
            size = r.choice([32, 32, 33, 64, 1, 2])
            low = r.choice([0, 1, 1, 4, 32])
            inner = [order, size, low, low + r.choice([0, 0, 1, 8])]
            inner += [r.choice([b"", bytes(size), b"\1" * size]), r.choice([1, 1, 2, 7])]
            spec = (tuple(leaf), tuple(inner), r.choice([0, 0, 3, 200]), r.choice([0, 0, 1]), r.choice([0, 1]))
        if self.odd(0.12):
            leaf, inner, top, low, pre = spec
            leaf, inner = list(leaf), list(inner)
            pick = r.randrange(12)
            if pick < 4:
                leaf[pick] = r.choice([-1, 3, 4, 5, 6, 9, 20])
            elif pick < 8:
                at = pick - 4
                odd = r.choice([-1, 0, 31, 2**31 - 1, -(2**31)])
                inner[at] = r.choice([[], [0], [1, 2], [0, 0], [-1, 0], [1, 0]]) if at == 0 else odd
            elif pick == 8:
                inner[5] = r.choice([0, 3, 4, 5, 6, 9, -2])
            elif pick == 9:
                top, low = r.choice([(-1, 0), (1, 5), (0, -1), (0, 2**31 - 1)])
            elif pick == 10:
                return None, tuple(inner), top, low, pre
            else:
                return tuple(leaf), None, top, low, pre
            spec = tuple(leaf), tuple(inner), top, low, pre
        return spec

    def node(self, spec, branch, child, fill=None):
        """Return the step that places child at a branch, and its parent."""
        r = self.r
        leaf, inner = spec[0] or KNOWN[0][0], spec[1] or KNOWN[1][1]
        order, size, low, high, empty, h = inner
        size = size if 0 < size < 80 else 32
        low = low if 0 <= low < 40 else 1
        high = high if low <= high < 60 else low
        head = bytes([r.choice([1, 2, 3])]) + r.randbytes(60)
        if inner[:4] == KNOWN[0][1][:4]:
            head = varint(r.randrange(1, 20) * 2) + varint(2 * r.randrange(300)) + varint(2 * r.randrange(300))
            left = b"\x20"
            if branch == 0:
                prefix, suffix = head + left, left + r.randbytes(32)
            else:
                prefix, suffix = head + left + r.randbytes(32) + left, b""
        else:
            count = max(1, len(order))
            side = lambda n: b"".join((fill if fill is not None else r.randbytes(size)) for _ in range(n))
            place = order.index(branch) if branch in order else 0
            prefix = head[: r.randint(low, high)] + side(place)
            suffix = side(count - 1 - place)
        return (h, prefix, suffix), digest(h, prefix + child + suffix)

    def exist(self, spec, key, value, branches, tops=()):
        """Build the proof fields and root below some shared top steps."""
        leaf = spec[0] or KNOWN[0][0]
        h, k, v, n, prefix = leaf
        if spec[:2] == KNOWN[0][:2]:
            prefix = b"\0" + varint(2) + varint(2 * self.r.randrange(500))
        got = digest(h, prefix + sized(n, digest(k, key)) + sized(n, digest(v, value)))
        steps = []
        for branch, fill in branches:
            step, got = self.node(spec, branch, got, fill)
            steps.append(step)
        for step in tops:
            got = digest(step[0], step[1] + got + step[2])
            steps.append(step)
        return [key, value, (h, k, v, n, prefix), steps], got

    def encode(self, proof):
        r = self.r
        key, value, leaf, steps = proof
        out = msg(1, key) + msg(2, value)
        if self.odd(0.01):
            return out
        op = leaf_op(leaf)
        if self.odd(0.02):
            # A repeated embedded message merges with the earlier one.
            out += msg(3, leaf_op((r.randrange(4), 0, 0, 0, b"zz")))
        if not self.odd(0.01):
            out += msg(3, op)
        for h, prefix, suffix in steps:
            step = signed(1, h)
            if self.odd(0.03):
                # Go keeps the tail of an earlier, longer value.
                step += msg(2, prefix + r.randbytes(r.choice([1, 40])))
                step += msg(3, suffix + bytes(r.choice([1, 33])))
            out += msg(4, step + msg(2, prefix) + msg(3, suffix))
        return out

    def damage(self, proof):
        r = self.r
        key, value, leaf, steps = proof
        pick = r.randrange(7)
        if pick == 0:
            key = r.choice([b"", key + b"x"])
        elif pick == 1:
            value = r.choice([b"", value + b"x"])
        elif pick == 2:
            leaf = list(leaf)
            leaf[r.randrange(4)] = r.choice([0, 1, 3, 9])
        elif pick == 3:
            leaf = (*leaf[:4], r.choice([b"", b"\1", b"\0\2\2\2", b"\0\1"]))
        elif steps:
            i = r.randrange(len(steps))
            h, a, b = steps[i]
            step = [(r.choice([0, 3, 4, 5, 6, 9]), a, b), (h, a[:-1], b), (h, a, b[1:]), (h, leaf[4] + a, b)]
            steps = [*steps[:i], step[pick - 4 if pick < 6 else r.randrange(4)], *steps[i + 1 :]]
        return [key, value, leaf, steps]

    def link(self, spec, value):
        """Chain a subroot as the value of the next existence proof."""
        r = self.r
        key = r.choice([b"ibc", b"acc", b"\xff\0"])
        order = (spec[1] or KNOWN[1][1])[0] or [0]
        branches = [(r.choice(order), None) for _ in range(r.randrange(4))]
        proof, root = self.exist(spec, key, value, branches)
        if self.odd(0.04):
            proof = self.damage(proof)
        return key, msg(1, self.encode(proof)), root

    def absence(self, spec):
        """Prove that a key lies between two neighbours, or at an edge."""
        r = self.r
        inner = spec[1] or KNOWN[1][1]
        order, empty = inner[0] or [0], inner[4]
        first, last = 0, len(order) - 1
        keys = sorted((r.randbytes(2).hex().encode() for _ in range(3)), key=lambda k: digest((spec[0] or KNOWN[0][0])[1], k) if spec[4] else k)
        fill = lambda: empty if empty and self.odd(0.7) else None
        edge = lambda b, n: [(b if self.odd(0.93) else r.choice(order), fill()) for _ in range(n)]
        if self.odd(0.5) and len(order) > 1:
            left_low, right_low = edge(last, r.randrange(3)), edge(first, r.randrange(3))
            left, a = self.exist(spec, keys[0], b"l", left_low)
            right, b = self.exist(spec, keys[2], b"r", right_low)
            at = r.randrange(len(order) - 1)
            step, _ = self.node(spec, at, a)
            other, _ = self.node(spec, at + 1, b)
            h, prefix, suffix = step
            size = len(b)
            low = inner[2] if 0 <= inner[2] < 40 else 1
            if inner[:4] == KNOWN[0][1][:4]:
                head = b"\x04\x02\x02"
                step, other = (h, head + b"\x20", b"\x20" + b), (h, head + b"\x20" + a + b"\x20", b"")
            else:
                cells = [r.randbytes(size) for _ in order]
                if at in order and at + 1 in order:
                    i, j = order.index(at), order.index(at + 1)
                    cells[i], cells[j] = a, b
                    head = b"\1" + bytes(max(0, low - 1)) if low else b""
                    step = (h, head + b"".join(cells[:i]), b"".join(cells[i + 1 :]))
                    other = (h, head + b"".join(cells[:j]), b"".join(cells[j + 1 :]))
            root = digest(step[0], step[1] + a + step[2])
            tops = []
            for _ in range(r.randrange(3)):
                top, root = self.node(spec, r.choice(order), root)
                tops.append(top)
            left[3] = [*left[3], step, *tops]
            right[3] = [*right[3], other, *tops]
        else:
            low = self.odd(0.5)
            one, root = self.exist(spec, keys[2 if low else 0], b"v", edge(first if low else last, r.randrange(5)))
            left, right = (None, one) if low else (one, None)
        if self.odd(0.06):
            left, right = right, left
        if self.odd(0.03):
            left = None
        if self.odd(0.08) and left:
            left = self.damage(left)
        if self.odd(0.08) and right:
            right = self.damage(right)
        body = msg(1, keys[1])
        body += msg(2, self.encode(left)) if left else b""
        body += msg(3, self.encode(right)) if right else b""
        key = keys[1] if self.odd(0.94) else keys[r.choice([0, 2])]
        return key, msg(2, body), root

    def case(self):
        r = self.r
        count = r.choice([1, 2, 2, 2, 3])
        specs = [self.spec() for _ in range(count)]
        if self.odd(0.3) and count == 2:
            specs = [KNOWN[0], KNOWN[1]]
        absent = self.odd(0.6)
        value = b"" if self.odd(0.02) else r.randbytes(r.choice([1, 32, 40]))
        if absent:
            links = [self.absence(specs[0])]
        else:
            links = [self.link(specs[0], value)]
        for spec in specs[1:]:
            links.append(self.link(spec, links[-1][2]))
        path = [key for key, _, _ in reversed(links)]
        proofs = [proof for _, proof, _ in links]
        root = links[-1][2]
        if self.odd(0.03):
            pick = r.randrange(7)
            if pick == 0:
                path.append(b"extra")
            elif pick == 1:
                proofs = proofs[:-1]
            elif pick == 2:
                proofs[r.randrange(count)] = r.choice([b"", msg(3, b""), msg(4, b""), msg(1, b""), msg(2, b"")])
            elif pick == 3:
                root = r.choice([b"", root + b"\0"])
            elif pick == 4:
                path[0] = b"\xffother"
            elif pick == 5:
                absent = not absent
            else:
                # The last oneof member wins.
                proofs[0] = proofs[0] + r.choice([msg(3, b""), msg(1, b"")])
        raw = b"".join(msg(1, p) for p in proofs)
        out = num_raw(absent) + num_raw(len(specs)) + b"".join(frame(spec_bytes(s)) for s in specs)
        out += frame(root) + num_raw(len(path)) + b"".join(map(frame, path))
        return out + frame(value) + frame(raw)


def num_raw(n):
    return varint(int(n))


def answers(program, data):
    rows = subprocess.run(program, input=data, capture_output=True, check=True)
    return [json.loads(x) for x in rows.stdout.decode().splitlines()]


if __name__ == "__main__":
    data = b"".join(Maker(i).case() for i in range(CASES))
    if go := os.environ.get("GO_ICS23"):
        with gzip.GzipFile(FIXTURE, "w", 9, mtime=0) as f:
            f.write(json.dumps(answers([go], data), separators=(",", ":")).encode())
    want = json.loads(gzip.decompress(FIXTURE.read_bytes()))
    got = answers([exe, "verify-ics23"], data)
    bad = [(i, a, b) for i, (a, b) in enumerate(zip(got, want, strict=True)) if a != b]
    counts = {str(c): sum(w[0] == c for w in want) for c in (0, 2, 4, 111222)}
    assert not bad, (len(bad), bad[:5])
    print(CASES, "ICS-23 cases matched", counts)
