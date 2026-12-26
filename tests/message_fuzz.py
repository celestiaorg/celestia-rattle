"""Generated messages of every registered type, compared with Go.

The generator fills known fields with plausible, boundary and broken values,
and sometimes reorders, repeats or splits them on the wire. The fixtures hold
the code, the gas and a digest of the data and log of each Go transaction.

To search beyond the fixtures, build the Go oracles (see go_vectors.py) and run
GO_ORACLES=<dir> python3 tests/message_fuzz.py <seed> [count] [type pattern]
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys

from cryptography.hazmat.primitives.asymmetric import ec

import import_hyper
import old_messages
import proven_state
from commit_vectors import exe
from go_vectors import RECORDS, text
from protocol import HERE, fields, frame, frames, msg, num
from signed_check import address, bech32, sign
from signed_redelegation import history
from signed_spend import any_msg, coin

SOURCE = HERE.parent / "src"
BLOCK = 120
SIGNERS = """signer authority creator owner sender from_address delegator_address
depositor voter proposer granter submitter admin relayer""".split()


def schema():
    """Read (name, message flags, fields) from the generated tables."""
    entry = r'\("([\w.]+)","[^"]*",(?:true|false),(\d+),&\[(.*?)\]\)'
    member = r"\((\d+),(\d+),(\d+),(true|false),(\d+)\)"
    names = [
        re.findall(r'\("(\w+)",(?:true|false)', line)
        for line in (SOURCE / "text_fields.rt").read_text().split("\n")
        if line.startswith("&[")
    ]
    rows = re.findall(entry, (SOURCE / "registry.rt").read_text())
    out = []
    for (name, flags, raw), labels in zip(rows, names, strict=False):
        found = [
            (int(f), int(k), int(c), many == "true", int(custom))
            for f, k, c, many, custom in re.findall(member, raw)
        ]
        assert len(found) == len(labels), name
        out.append((name, int(flags), [(*x, n) for x, n in zip(found, labels)]))
    return out


# The releases in the fixtures do not register the types of cosmos-sdk v0.46.
TYPES = [
    (name, 0 if name in old_messages.MESSAGES else flags, members)
    for name, flags, members in schema()
]
INDEX = {name: i for i, (name, _, _) in enumerate(TYPES)}
MESSAGES = [
    i
    for i, (name, flags, _) in enumerate(TYPES)
    if flags & 1 and ".Msg" in name and not name.endswith("Response")
]
NEW = re.compile("fibre|valaddr|NativeSynthetic")
GOV = bech32(sha256(b"gov").digest()[:20])
IDS = [
    *(getattr(import_hyper, n) for n in "mailbox ism zk hook merkle igp token".split()),
    "0x" + "00" * 32,
    "0x" + "11" * 32,
]
URLS = [b"/cosmos.bank.v1beta1.MsgSend", b"/cosmos.gov.v1.MsgVote", b"x", b""]


class Generator:
    def __init__(self, seed, version, others, validator):
        self.random = random.Random(seed)
        self.others = others
        self.validator = validator
        self.types = [i for i in MESSAGES if version > 9 or not NEW.search(TYPES[i][0])]

    def pick(self, *values):
        return values[self.random.randrange(len(values))]

    def chance(self, p):
        return self.random.random() < p

    def string(self, name, custom, me):
        pick, has = self.pick, lambda *parts: any(p in name for p in parts)
        if custom == 1:
            return pick(b"1", b"0", b"5", b"-3", b"1000", b"9" * 30, b"%d" % 2**128)
        if custom == 2:
            return pick(b"0", b"-3", *(b"%d" % (n * 10**16) for n in (5, 50, 100, 200)))
        if custom == 3:
            return pick(*IDS).encode()
        if name in SIGNERS:
            return me if self.chance(0.93) else pick(b"", self.others[1], GOV, b"x")
        if name.startswith("validator_") and has("addr"):
            return (
                self.validator if self.chance(0.8) else pick(b"", self.others[1], b"x")
            )
        if has("address") or name in ("grantee", "receiver", "recipient", "new_owner"):
            if self.chance(0.15):
                return pick(b"", b"x", self.validator)
            return pick(*self.others, me, GOV)
        if has("denom"):
            return pick(b"utia", b"utia", b"atom", b"", b"x!", b"ibc/" + b"A" * 64)
        if has("amount"):
            return pick(b"1", b"5", b"1000", b"0", b"-1", b"", b"x", b"9" * 80, b"01")
        if has("client_id"):
            return pick(
                b"07-tendermint-0", b"07-tendermint-0", b"06-solomachine-0", b"x", b""
            )
        if has("connection"):
            return pick(
                b"connection-0", b"connection-localhost", b"connection-9", b"x", b""
            )
        if has("channel"):
            return pick(b"channel-0", b"channel-0", b"channel-9", b"x", b"")
        if has("port"):
            return pick(b"transfer", b"transfer", b"icahost", b"x", b"")
        if has("type_url"):
            return pick(*URLS)
        if name in ("metadata", "memo"):
            return pick(b"", b"x", b"{}", b"x" * 300)
        if has("rate", "weight", "quorum", "threshold"):
            return pick(
                b"0", b"0.5", b"1", b"-1", b"x", b"", b"1.000000000000000000", b"0.1"
            )
        if has("hash", "commitment", "root"):
            return pick(bytes(32), b"\1" * 32, b"", b"x")
        if name.endswith("id"):
            return pick(*IDS).encode() if self.chance(0.7) else pick(b"", b"x", b"1")
        return pick(
            b"", b"x", b"celestia", b"\0", b"\xff", b"1", bytes(32), b"0x" + b"0" * 64
        )

    def nested(self, me, depth):
        client = "ibc.lightclients.tendermint.v1.ClientState"
        i = self.pick(*self.types) if self.chance(0.6) else INDEX[client]
        if self.chance(0.7):
            return any_msg(b"/" + TYPES[i][0].encode(), self.message(i, me, depth + 1))
        return self.pick(
            any_msg(b"/cosmos.bank.v1beta1.SendAuthorization", msg(1, coin(5))),
            any_msg(
                b"/cosmos.authz.v1beta1.GenericAuthorization", msg(1, self.pick(*URLS))
            ),
            any_msg(b"/cosmos.feegrant.v1beta1.BasicAllowance", msg(1, coin(5))),
            any_msg(b"/cosmos.crypto.ed25519.PubKey", msg(1, bytes(self.pick(31, 32)))),
            any_msg(b"/x", b""),
            b"",
        )

    def message(self, ty, me, depth=0):
        """Encode a message, one time in four in an unusual way."""
        out = self.plain(ty, me, depth)
        if not self.chance(0.25):
            return out
        parts = [*fields(out)]
        if extra := [*fields(self.plain(ty, me, depth))]:
            parts.append(self.pick(*extra))
        if self.chance(0.1):
            # Only an Any keeps an unknown field, whose number has bit 1024 set.
            parts.append((self.pick(1024, 1127, 5000), self.pick(7, b"x")))
        if self.chance(0.7):
            self.random.shuffle(parts)
        return b"".join(
            msg(k, v) if isinstance(v, bytes) else num(k, v) for k, v in parts
        )

    def plain(self, ty, me, depth):
        name, _, members = TYPES[ty]
        if name == "google.protobuf.Any":
            return self.nested(me, depth)
        if name == "cosmos.base.v1beta1.Coin" and self.chance(0.8):
            return msg(1, b"utia") + msg(2, b"%d" % self.pick(1, 5, 1000, 10**7))
        out = b""
        for field, kind, child, many, custom, label in members:
            count = 0 if self.chance(0.2 if depth else 0.12) else 1
            if many and count:
                count = self.pick(1, 1, 1, 2)
            for _ in range(count):
                out += self.value(field, kind, child, custom, label, me, depth)
        return out

    def value(self, field, kind, child, custom, label, me, depth):
        if kind in (9, 12):
            return msg(field, self.string(label, custom, me))
        if kind != 11:
            wide = [2**63 - 1, 2**64 - 1, 2**63] if kind in (3, 4) else []
            n = self.pick(0, 1, 1, 1, 2, 3, 5, 100, 2**31 - 1, *wide)
            return num(field, n % 2 if kind == 8 else n)
        if custom == 4:
            seconds = self.pick(0, 1, 1700000000, 1900000000, 2**64 - 62135596800)
            return msg(field, num(1, seconds) + self.pick(b"", num(2, 5)))
        if custom == 8 or TYPES[child][0].endswith("Duration"):
            return msg(field, num(1, self.pick(0, 1, 3600, 1814400, 2**64 - 1, 2**62)))
        return msg(field, self.message(child, me, depth + 1) if depth < 5 else b"")


def scenario(seed, version, count, pattern=""):
    """Return the ABCI requests and the type name of each generated message."""
    records = history("v9-empty" if version == 9 else "empty")
    init = dict(fields(next(fields(records[0]))[1]))
    g = json.loads(init[5])
    keys = [ec.derive_private_key(1000 + i, ec.SECP256K1()) for i in range(count + 2)]
    users = [address(k) for k in keys]
    for i, user in enumerate(users, 2):
        entry = dict(g["auth"]["accounts"][0], address=user.decode(), pub_key=None)
        g["auth"]["accounts"].append(entry | dict(account_number=str(i), sequence="0"))
        coins = [dict(denom="utia", amount="1000000")]
        g["bank"]["balances"].append(dict(address=user.decode(), coins=coins))
    proven_state.genesis(g, *users[:2], [bytes(32)] * 3)
    import_hyper.configure(g, *users[:2])
    coins = [
        c for b in g["bank"]["balances"] for c in b["coins"] if c["denom"] == "utia"
    ]
    g["bank"]["supply"][0]["amount"] = str(sum(int(c["amount"]) for c in coins))
    host = dict(host_enabled=True, allow_messages=["*"])
    g["interchainaccounts"]["host_genesis_state"].update(port="icahost", params=host)
    g["circuit"]["disabled_type_urls"] = []
    params = b"".join(msg(k, v) for k, v in fields(init[3]) if k != 4)
    first = msg(1, init[1]) + msg(2, init[2]) + msg(3, params + msg(4, num(1, version)))
    first += msg(5, json.dumps(g).encode()) + num(6, init[6])

    def tx(i, item):
        return sign(
            keys[i],
            users[i],
            seq=0,
            account=2 + i,
            chain=init[2],
            messages=[item],
            gas=400000,
            fee_amount=10000,
        )

    gentx = g["genutil"]["gen_txs"][0]["body"]["messages"][0]
    validator = gentx["validator_address"].encode()
    make = Generator(seed, version, users[:2], validator)
    types = [i for i in make.types if re.search(pattern, TYPES[i][0])]
    stake = msg(1, users[0]) + msg(2, validator) + msg(3, coin(200000))
    names, blocks = [], [
        [tx(0, any_msg(b"/cosmos.staking.v1beta1.MsgDelegate", stake))]
    ]
    for i in range(count):
        if i % BLOCK == 0:
            blocks.append([])
        ty = make.pick(*types)
        names.append(TYPES[ty][0])
        item = any_msg(b"/" + names[-1].encode(), make.message(ty, users[i + 2]))
        blocks[-1].append(tx(i + 2, item))
    requests = [msg(5, first)]
    for h, txs in enumerate(blocks):
        header = next(fields(records[2 * h + 1]))[1]
        requests += [msg(20, b"".join(msg(1, t) for t in txs) + header), msg(11)]
    return requests, ["stake", *names]


def outcomes(command, requests):
    """Return the transaction rows and the app hashes, or the exception."""
    raw = b"".join(map(frame, requests))
    rows, hashes = [], []
    for reply in frames(
        subprocess.run(command, input=raw, stdout=subprocess.PIPE).stdout
    ):
        kind, body = next(fields(reply))
        if kind == 1:
            hashes.append(dict(fields(body))[1].decode(errors="replace").split("\n")[0])
            break
        if kind != 21:
            continue
        for d in (dict(fields(v)) for k, v in fields(body) if k == 2):
            log = text(d.get(3, b"")).replace("\xa0", " ")
            detail = sha256(d.get(2, b"") + b"\0" + log.encode())
            rows.append([d.get(1, 0), d.get(6, 0), detail.hexdigest()[:8]])
        hashes.append(dict(fields(body))[5].hex())
    return dict(rows=rows, hashes=hashes)


def check(version, seed, count, pattern="", path=None):
    requests, names = scenario(seed, version, count, pattern)
    digest = sha256(b"".join(map(frame, requests))).hexdigest()
    if folder := os.getenv("GO_ORACLES"):
        want = outcomes([Path(folder) / f"go-v{version}"], requests) | dict(
            input=digest
        )
        if path:
            path.write_text(
                json.dumps(want, separators=(",", ":")).replace("],", "],\n") + "\n"
            )
    if path:
        want = json.loads(path.read_text())
        # Changed tables or a changed generator need a new recording.
        assert want["input"] == digest, "stale fixture"
    got = outcomes([exe, "abci-signed"], requests)
    pairs = [*zip(names, want["rows"], got["rows"])]
    failures = [(i, *p) for i, p in enumerate(pairs) if p[1] != p[2]]
    codes = {r[0] for r in want["rows"]}
    print(
        f"v{version} seed {seed}: {len(want['rows'])} transactions, codes {sorted(codes)}"
    )
    assert not failures, "\n".join(map(str, failures[:12]))
    assert want["hashes"] == got["hashes"], (want["hashes"], got["hashes"])
    assert len(pairs) == count + 1


NESTED = "MsgExec|MsgSubmitProposal|MsgGrant"

if __name__ == "__main__":
    for v in (9, 10, 11):
        if len(sys.argv) > 1:
            count = int(sys.argv[2]) if len(sys.argv) > 2 else 720
            check(v, int(sys.argv[1]), count, *sys.argv[3:4])
        else:
            check(v, v, 720, path=RECORDS / f"message-fuzz-v{v}.json")
            check(v, 200 + v, 480, NESTED, RECORDS / f"message-fuzz-nested-v{v}.json")
