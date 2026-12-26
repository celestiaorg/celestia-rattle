"""Tendermint clients of a hostile chain, compared with Go.

The attacker picks the parameters of each client and signs its headers, so the
times, heights, voting powers and proof specifications can be extreme.

To search beyond the fixtures, build the Go oracles (see go_vectors.py) and run
GO_ORACLES=<dir> python3 tests/client_fuzz.py <seed> [count]
"""

import json
import os
import random
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import go_vectors
import message_fuzz as fuzz
from commit_vectors import exe
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from proposal_fuzz import genesis
from protocol import fields, frame, frames, msg, num
from proven_state import leaf
from signed_check import address, sign
from signed_redelegation import history
from signed_spend import any_msg

TM = b"/ibc.lightclients.tendermint.v1."
CLIENT = b"/ibc.core.client.v1.Msg"
NOW = 1791955755
KEYS = [Ed25519PrivateKey.from_private_bytes(bytes([i + 1]) * 32) for i in range(6)]
PUBS = [k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw) for k in KEYS]


def merkle(items):
    if not items:
        return sha256(b"").digest()
    if len(items) == 1:
        return sha256(b"\0" + items[0]).digest()
    k = 1
    while k * 2 < len(items):
        k *= 2
    return sha256(b"\1" + merkle(items[:k]) + merkle(items[k:])).digest()


def some(tag, value):
    if isinstance(value, bytes):
        return msg(tag, value) if value else b""
    return num(tag, value % 2**64) if value else b""


def stamp(t):
    return some(1, t[0]) + some(2, t[1])


def duration(ns):
    return some(1, ns // 10**9) + some(2, ns % 10**9)


class Chain:
    """One counterparty chain with its own idea of time and power."""

    def __init__(self, r):
        self.r = r
        rev = r.choice([0, 1, 1, 1, 7, 2**63 - 1, 2**63, 2**64 - 1])
        self.revision = rev
        self.name = b"c-%d" % rev if rev else r.choice([b"c", b"c-0", b"c-01", b"-1"])
        self.height = r.choice([1, 1, 5, 7, 2**62, 2**63 - 3, 2**63 - 1, 2**64 - 1])
        self.time = self.moment()
        self.unbonding = r.choice([10**9, 10**16, 2**63 - 1, 2**63 - 1, 2**63 - 1])
        self.trusting = r.choice([1, 10**9, 9 * 10**14, 9 * 10**15, 2**63 - 2])
        self.drift = r.choice([1, 10**9, 10**16, 2**63 - 1, 2**63 - 1])
        self.level = r.choice(
            [(1, 3), (1, 3), (1, 3), (2, 3), (1, 1), (2**62, 2**63 - 1), (2**63, 2)]
        )
        self.vals = self.committee()
        self.root = bytes(32)

    def moment(self):
        r = self.r
        return r.choice(
            [
                (NOW - 10, 0),
                (NOW - 10, 5),
                (NOW, 999999999),
                (NOW + 3600, 1),
                (1, 0),
                (9223372036, 854775807),
                (9223372036, 854775808),
                (18446744073, 709551616),
                (253402300799, 999999999),
            ]
        )

    def committee(self):
        r = self.r
        n = r.choice([1, 1, 2, 3, 4])
        big = r.choice(
            [[1], [1], [1, 10], [1, 2**57], [2**60 - 1], [2**58], [2**62, 2**63 - 1]]
        )
        vals = [(r.choice(big), i) for i in r.sample(range(6), n)]
        address = lambda v: sha256(PUBS[v[1]]).digest()[:20]
        return sorted(vals, key=lambda v: (-v[0], address(v)))

    @staticmethod
    def digest(vals):
        return merkle([msg(1, msg(1, PUBS[i])) + some(2, p) for p, i in vals])

    def spec(self):
        r = self.r
        if r.random() < 0.05:
            return b""
        n = lambda *v: r.choice(v) if r.random() < 0.15 else v[0]
        head = num(1, n(1, 0, 2, 9)) + some(2, n(0, 1, 9)) + some(3, n(1, 0, 9))
        head += some(4, n(1, 0, 8, 9)) + some(5, n(b"\0", b"", b"\1"))
        order = n(b"\0\1", b"", b"\1\0", b"\0", b"\0\0", b"\5\1", b"\0\1\2")
        inner = some(1, order) + some(2, n(32, 0, 33, 2**64 - 1, 2**31 - 1))
        inner += some(3, n(1, 0, 2**64 - 1, 2**31 - 1)) + some(
            4, n(1, 0, 40, 2**64 - 1)
        )
        inner += some(6, n(1, 0, 9)) + some(5, n(b"", b"x"))
        out = msg(1, head) if r.random() < 0.97 else b""
        out += msg(2, inner) if r.random() < 0.97 else b""
        return out + some(3, n(0, 1, 2**64 - 1)) + some(4, n(0, 1, 2**64 - 1))

    def state(self, height=None):
        r = self.r
        at = some(1, self.revision) + some(2, self.height if height is None else height)
        out = msg(1, self.name) + msg(
            2, some(1, self.level[0]) + some(2, self.level[1])
        )
        out += msg(3, duration(self.trusting)) + msg(4, duration(self.unbonding))
        out += msg(5, duration(self.drift)) + msg(6) + msg(7, at)
        for _ in range(r.choice([2] * 12 + [1, 0, 3])):
            out += msg(8, self.spec())
        out += (
            msg(9, b"upgrade") + msg(9, b"upgradedIBCState")
            if r.random() < 0.9
            else b""
        )
        return any_msg(TM + b"ClientState", out)

    def consensus(self):
        out = msg(1, stamp(self.time)) + msg(2, msg(1, self.root))
        return any_msg(TM + b"ConsensusState", out + msg(3, self.digest(self.vals)))

    def header(self, trusted):
        """Sign a later, equal or earlier header, mostly with enough power."""
        r = self.r
        step = r.choice([1, 1, 1, 1, 1, 2, 2, 10, 0, -1, 2**62])
        height = (self.height + step) % 2**64
        near = [(self.time[0] + n, self.time[1]) for n in (1, 1, 1, 0, -1)]
        time = r.choice([*near, self.moment()])
        vals = self.vals if r.random() < 0.7 else self.committee()
        following = vals if r.random() < 0.7 else self.committee()
        parts = [
            some(1, 11 if r.random() < 0.97 else 2**64 - 1) + some(2, r.choice([0, 1])),
            some(1, self.name),
            some(1, height),
            stamp(time),
            msg(1, bytes(32)) + msg(2, num(1, 1) + msg(2, bytes(32))),
            *[msg(1, bytes(32))] * 2,
            msg(1, self.digest(vals)),
            msg(1, self.digest(following)),
            *[msg(1, bytes(32))] * 5,
        ]
        parts[10] = msg(1, r.randbytes(32))
        raw = msg(1, parts[0]) + parts[1].replace(b"\x0a", b"\x12", 1) + some(3, height)
        raw += msg(4, parts[3]) + msg(5, parts[4])
        proposer = sha256(PUBS[vals[0][1]]).digest()[:20]
        for tag, part in enumerate(parts[5:13], 6):
            raw += some(tag, dict(fields(part)).get(1, b""))
        parts[13] = msg(1, proposer)
        raw += msg(14, proposer)
        bid = msg(1, merkle(parts)) + msg(2, num(1, 1) + msg(2, bytes(32)))
        commit = some(1, height) + msg(3, bid)
        doc = b"\x08\x02" + (b"\x11" + height.to_bytes(8, "little") if height else b"")
        doc += msg(4, bid) + msg(5, stamp(time)) + msg(6, self.name)
        committee = b""
        for power, i in vals:
            who = sha256(PUBS[i]).digest()[:20]
            committee += msg(1, msg(1, who) + msg(2, msg(1, PUBS[i])) + some(3, power))
            if r.random() < 0.05:
                old = num(1, (-62135596800) % 2**64)
                commit += msg(4, num(1, 1) + msg(3, old))
                continue
            seal = KEYS[i].sign(frame(doc))
            commit += msg(
                4, num(1, 2) + msg(2, who) + msg(3, stamp(time)) + msg(4, seal)
            )
        total = r.choice([0, 0, sum(p for p, _ in vals)])
        committee += dict_msg(2, fields(committee)) + some(3, total)
        old = b"".join(
            msg(
                1,
                msg(1, sha256(PUBS[i]).digest()[:20])
                + msg(2, msg(1, PUBS[i]))
                + some(3, p),
            )
            for p, i in trusted[1]
        )
        old += dict_msg(2, fields(old))
        at = some(1, self.revision) + some(2, trusted[0])
        out = msg(1, msg(1, raw) + msg(2, commit)) + msg(2, committee) + msg(3, at)
        return out + msg(4, old), (height, following, time)


def dict_msg(tag, items):
    """Repeat the first validator as the proposer."""
    return msg(tag, next(v for _, v in items))


def scenario(seed, version, count, names=None):
    """Build two blocks, and the second needs the client names of the first."""
    records = history("v9-empty" if version == 9 else "empty")
    init = dict(fields(next(fields(records[0]))[1]))
    keys = [
        ec.derive_private_key(1000 + i, ec.SECP256K1()) for i in range(4 * count + 2)
    ]
    users = [address(k) for k in keys]
    r = random.Random(seed)
    first, later = [], [[], [], []]

    def tx(i, item):
        return sign(
            keys[i],
            users[i],
            seq=0,
            account=2 + i,
            chain=init[2],
            messages=[item],
            gas=900000,
            fee_amount=10000,
        )

    for i in range(count):
        c = Chain(r)
        ids = range(2 + i, 2 + i + 4 * count, count)
        me, *others = [users[n] for n in ids]
        upgraded = any_msg(TM + b"ClientState", b"")
        path = b"upgradedIBCState/%d/upgradedClient" % c.height
        proof, root = leaf(path, upgraded)
        store, c.root = leaf(b"upgrade", root)
        proofs = msg(1, msg(1, proof)) + msg(1, msg(1, store))
        body = msg(1, c.state()) + msg(2, c.consensus()) + msg(3, me)
        first.append(tx(ids[0], any_msg(CLIENT + b"CreateClient", body)))
        name = names[i] if names else b"07-tendermint-0"
        trusted = c.height, c.vals
        one, after = c.header(trusted)
        two, _ = c.header(trusted)
        update = msg(1, name) + msg(2, any_msg(TM + b"Header", one)) + msg(3, others[0])
        later[0].append(tx(ids[1], any_msg(CLIENT + b"UpdateClient", update)))
        if r.random() < 0.5:
            trusted = after[0], after[1]
        c.height = after[0] if r.random() < 0.7 else c.height
        third, _ = c.header(trusted)
        bad = any_msg(TM + b"Misbehaviour", msg(1, name) + msg(2, one) + msg(3, two))
        good = any_msg(TM + b"Header", third)
        item = r.choice([bad, good, good])
        update = msg(1, name) + msg(2, item) + msg(3, others[1])
        later[1].append(tx(ids[2], any_msg(CLIENT + b"UpdateClient", update)))
        state = any_msg(TM + b"ClientState", b"")
        consensus = any_msg(TM + b"ConsensusState", b"")
        if r.random() < 0.5:
            state, consensus = c.state(), c.consensus()
        body = msg(1, name) + msg(2, state) + msg(3, consensus) + msg(4, proofs)
        body += msg(5, proofs) + msg(6, others[2])
        later[2].append(tx(ids[3], any_msg(CLIENT + b"UpgradeClient", body)))
    requests = [genesis(version, 4 * count)]
    for h, txs in enumerate([first, *later] if names else [first]):
        header = next(fields(records[2 * h + 1]))[1]
        requests += [msg(20, b"".join(msg(1, t) for t in txs) + header), msg(11)]
    return requests


def created(command, requests):
    """Read the name that each transaction gave to its client."""
    raw = b"".join(map(frame, requests))
    out = subprocess.run(command, input=raw, stdout=subprocess.PIPE, check=True).stdout
    block = next(b for r in frames(out) for k, b in fields(r) if k == 21)
    names = []
    for result in (v for k, v in fields(block) if k == 2):
        found = [
            dict(fields(a))[2]
            for k, e in fields(result)
            if k == 7 and b"create_client" in e
            for n, a in fields(e)
            if n == 2 and dict(fields(a))[1] == b"client_id"
        ]
        names.append(found[0] if found else b"07-tendermint-0")
    return names


def check(version, seed, count, path=None):
    names = created([exe, "abci-signed"], scenario(seed, version, count))
    requests = scenario(seed, version, count, names)
    digest = sha256(b"".join(map(frame, requests))).hexdigest()
    if folder := os.getenv("GO_ORACLES"):
        want = fuzz.outcomes([Path(folder) / f"go-v{version}"], requests)
        want["input"] = digest
        if path:
            text = json.dumps(want, separators=(",", ":")).replace("],", "],\n")
            path.write_text(text + "\n")
    if path:
        want = json.loads(path.read_text())
        assert want["input"] == digest, "stale fixture"
    got = fuzz.outcomes([exe, "abci-signed"], requests)
    rows = [*zip(want["rows"], got["rows"])]
    failures = [(i // count, i % count, *p) for i, p in enumerate(rows) if p[0] != p[1]]
    blocks = [want["rows"][i * count : (i + 1) * count] for i in range(4)]
    print(f"v{version} seed {seed}:", [sum(r[0] == 0 for r in b) for b in blocks])
    assert not failures, "\n".join(map(str, failures[:12]))
    assert want["hashes"] == got["hashes"], (want["hashes"], got["hashes"])


if __name__ == "__main__":
    for v in (9, 10, 11):
        if len(sys.argv) > 1:
            check(v, int(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 100)
        else:
            check(v, 4, 100, go_vectors.RECORDS / f"client-fuzz-v{v}.json")
