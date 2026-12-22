"""Signed cross-round vote transcripts against celestia-rs HeightVoteSet."""

from hashlib import sha256
from random import Random
from subprocess import check_output

from commit_vectors import exe
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import fields, frame, frames, msg, num


def fixture(enable, size=4):
    chain = b"height-test"
    keys = [Ed25519PrivateKey.generate() for _ in range(size)]
    pub = [k.public_key().public_bytes_raw() for k in keys]
    addr = [sha256(k).digest()[:20] for k in pub]
    members = [msg(1, a) + msg(2, msg(1, p)) + num(3, 1) for a, p in zip(addr, pub)]
    vals = b"".join(msg(1, v) for v in members) + msg(2, members[0])
    root = check_output([exe, "consensus", "validator_set"], input=vals)
    a, b = [
        msg(1, bytes([i]) * 32) + msg(2, num(1, 1) + msg(2, b"p" * 32)) for i in (1, 2)
    ]
    nil = msg(2)

    def vote(r, i, bid=a, kind=1, peer=b"a", bad=False):
        ts = num(1, 1712000000 + r)
        pos = (
            b"\x11"
            + (3).to_bytes(8, "little")
            + (b"\x19" + r.to_bytes(8, "little") if r else b"")
        )
        doc = (
            num(1, kind)
            + pos
            + (msg(4, bid) if bid != nil else b"")
            + msg(5, ts)
            + msg(6, chain)
        )
        sig = keys[(i + int(bad)) % size].sign(frame(doc))
        body = (
            num(1, kind)
            + num(2, 3)
            + num(3, r)
            + msg(4, bid)
            + msg(5, ts)
            + msg(6, addr[i])
            + num(7, i)
            + msg(8, sig)
        )
        if enable and kind == 2 and bid != nil:
            ext = b"app"
            signed = keys[i].sign(frame(msg(1, ext) + pos + msg(4, chain)))
            body += msg(9, ext) + msg(10, signed)
        return num(1, 2) + msg(4, peer) + msg(5, body)

    def propose(r, i, bid=a, pol=-1):
        ts = num(1, 1712000000 + r)
        pos = (
            b"\x11"
            + (3).to_bytes(8, "little")
            + (b"\x19" + r.to_bytes(8, "little") if r else b"")
        )
        tail = (num(4, pol % (2**64)) if pol else b"") + msg(5, bid) + msg(6, ts)
        doc = num(1, 32) + pos + tail + msg(7, chain)
        return (
            num(1, 32) + num(2, 3) + num(3, r) + tail + msg(7, keys[i].sign(frame(doc)))
        )

    return (
        (msg(1, chain) + num(2, 3) + msg(5, vals) + msg(6, root) + num(7, enable)),
        vote,
        a,
        b,
        nil,
        propose,
    )


def history(seed, enable, size=4):
    rng = Random(seed)
    header, vote, a, b, nil, _ = fixture(enable, size)

    def observe(action, r, kind=1, peer=b"a", bid=a):
        return num(1, action) + num(2, r) + num(3, kind) + msg(4, peer) + msg(6, bid)

    ops = [
        observe(4, 0),
        observe(3, 11),
        vote(11, 0),
        vote(7, 0),
        vote(9, 0),
        vote(9, 0, peer=b"b"),
        vote(9, 1),
        vote(9, 2),
        observe(1, 2),
        vote(0, 0),
        vote(0, 1),
        vote(0, 2),
        vote(1, 0, b),
        observe(3, 1),
        observe(3, 1, bid=b),
        vote(1, 0),
        vote(1, 1),
        vote(1, 2),
        vote(1, 3, nil),
        observe(1, 9),
        observe(1, 8),
        observe(1, 5),
        observe(1, 10),
    ]
    for _ in range(110):
        r = rng.randrange(15)
        kind = rng.choice([1, 2])
        peer = rng.choice([b"a", b"b", b"c"])
        bid = rng.choice([a, b, nil])
        action = rng.choice([1, 2, 2, 2, 2, 3, 4])
        ops.append(
            vote(r, rng.randrange(size), bid, kind, peer, rng.random() < 0.07)
            if action == 2
            else observe(action, r, kind, peer, bid)
        )
    return header + b"".join(msg(8, o) for o in ops)


if __name__ == "__main__":
    raw = b"".join(frame(history(i, e)) for i in range(10) for e in (0, 3))
    raw += b"".join(frame(history(42, 3, n)) for n in [63, 64, 65, 130])
    expected = check_output(["target/nodestore_oracle", "--height-votes"], input=raw)
    actual = check_output([exe, "consensus", "height-votes"], input=raw)
    count = 0
    for i, (a, b) in enumerate(zip(frames(actual), frames(expected), strict=True)):
        for j, ((_, x), (_, y)) in enumerate(zip(fields(a), fields(b), strict=True)):
            count += 1
            assert x == y, (i, j, dict(fields(x)), dict(fields(y)))
    print(count, "cross-round vote operations matched")
