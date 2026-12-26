"""Execute recorded blocks of old app versions and compare each one with Go.

Usage: go_replay.py [NAME[@SNAPSHOT][+NAME]...[:HEIGHT[-HEIGHT]]...] [--each | --restart]

A recording in celestia-rs holds the state after one block as key and value
pairs, and the later blocks with their results and store changes. The trees
that this test builds do not have the shape of the trees in Go, so it compares
the content of the stores and not the roots. A recording that starts with a
genesis file has the same trees, so the test also compares its roots. A+B goes
on with recording B after the last block of A.

With --each, every block starts from the state of Go, so one difference does
not change the blocks after it.
"""
import argparse
import base64
import codecs
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("CELESTIA_REPLAYS", os.getenv("CELESTIA_RS", "../celestia-rs")))
FIXTURES = ROOT / "conformance/fixtures/synthetic"
# The recordings that this program must match. A chain of them from genesis also
# has the roots and the app hash of Go in the blocks of the later versions.
NAMES = """
failures-v1-v3 gov-v1-v3 staking-v1-v3 amino-v1-v3
consensus/v1-v3 ibc-v2 ibc-v2-tm solomachine-v1 v3-ibc+v3-ibc-v4 v3-rich+v3-rich-v4 v3-history-v4
v1-v3+v4 v1-v3+v4-tm v1-v3+v4-probes v1-v3+v4-evidence
v1-v3+v4-to-v5+v5 v1-v3+v4-to-v5+v5-tm v1-v3+v4-to-v5+v5-probes v1-v3+v4-to-v5+v5-evidence
v1-v3+v4-to-v5+v5-to-v6+v6
v1-v3+v4-to-v5+v5-to-v6+v6-tm
v1-v3+v4-to-v5+v5-to-v6+v6-probes
v1-v3+v4-to-v5+v5-to-v6+v6-evidence
v1-v3+v4-to-v5+v5-to-v6+v6-to-v8+v8
v1-v3+v4-to-v5+v5-to-v6+v6-to-v8+v8-tm
v1-v3+v4-to-v5+v5-to-v6+v6-to-v8+v8-probes
v1-v3+v4-to-v5+v5-to-v6+v6-to-v8+v8-evidence
v1-v3+v4-to-v5+v5-to-v6+v6-to-v8+v8-to-v9+v9
v1-v3+v4-to-v5+v5-to-v6+v6-to-v8+v8-to-v9+v9-tm
v1-v3+v4-to-v5+v5-to-v6+v6-to-v8+v8-to-v9+v9-probes
v1-v3+v4-to-v5+v5-to-v6+v6-to-v8+v8-to-v9+v9-evidence
v1-v3+v4-to-v5+v5-to-v6+v6-to-v8+v8-to-v9+v9-to-v10+v10-to-v11+v11
v1-v3@3 v1-v3@5 v1-v3@7 v1-v3@12+v4 staking-v1-v3@9 staking-v1-v3@13 staking-v1-v3@27
ibc-v2@39 ibc-v2@72 ibc-v2@100 ibc-v2@120
restart/v1-v3+v4-to-v5 restart/staking-v1-v3 restart/failures-v1-v3
""".split()

# A Go string with bytes that are not UTF-8 has one U+FFFD for each in JSON.
codecs.register_error("go", lambda e: ("\ufffd", e.start + 1))


def uint(n):
    n &= (1 << 64) - 1
    out = bytearray()
    while n >= 128:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes(out + bytes([n]))


def msg(tag, data):
    return uint(tag * 8 + 2) + uint(len(data)) + data


def opt(tag, data):
    return msg(tag, data) if data else b""


def num(tag, n):
    return uint(tag * 8) + uint(n) if n else b""


def number(raw, at):
    n = shift = 0
    while True:
        b = raw[at]
        n |= (b & 127) << shift
        at, shift = at + 1, shift + 7
        if b < 128:
            return n, at


def fields(raw):
    at, out = 0, {}
    while at < len(raw):
        tag, at = number(raw, at)
        value, at = number(raw, at)
        if tag % 8 == 2:
            value, at = raw[at:at + value], at + value
        elif tag % 8 != 0:
            raise ValueError(tag)
        out.setdefault(tag // 8, []).append(value)
    return out


def signed(n):
    return n - (1 << 64) if n >> 63 else n


def one(m, tag, default=b""):
    return m.get(tag, [default])[-1]


def text(m, tag):
    return one(m, tag).decode("utf-8", "go")


def lines(path):
    with gzip.open(path) as f:
        return [json.loads(line) for line in f]


def pairs(items):
    return {bytes.fromhex(k): bytes.fromhex(v) for k, v in items}


def timestamp(s):
    whole, _, part = s.rstrip("Z").partition(".")
    at = datetime.fromisoformat(whole).replace(tzinfo=timezone.utc)
    seconds = int((at - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds())
    return num(1, seconds) + num(2, int(part.ljust(9, "0")))


def header(h):
    raw = bytes.fromhex
    version = num(1, int(h["version"].get("block", 0))) + num(2, int(h["version"]["app"]))
    last = h["last_block_id"]
    parts = num(1, last["parts"]["total"]) + opt(2, raw(last["parts"]["hash"]))
    return (msg(1, version) + opt(2, h["chain_id"].encode()) + num(3, int(h["height"]))
            + msg(4, timestamp(h["time"])) + msg(5, opt(1, raw(last["hash"])) + msg(2, parts))
            + b"".join(opt(tag, raw(h[name])) for tag, name in enumerate(
                ["last_commit_hash", "data_hash", "validators_hash", "next_validators_hash",
                 "consensus_hash", "app_hash", "last_results_hash", "evidence_hash",
                 "proposer_address"], 6)))


def inner(tx):
    """The transaction in a BlobTx, which is what a block executes."""
    try:
        m = fields(tx)
        return m[1][0] if m.get(3) == [b"BLOB"] else tx
    except (ValueError, IndexError):
        return tx


def ordered(powers):
    return sorted(powers.items(), key=lambda v: (-v[1], v[0]))


def validators(staking):
    """The validator set as Go keeps it: the last power of each operator."""
    out = {}
    for key, value in staking.items():
        if key[0] == 0x11:
            key = one(fields(one(fields(staking[b"\x21" + key[1:]]), 2)), 2)
            key = one(fields(key), 1)
            out[hashlib.sha256(key).digest()[:20]] = one(fields(value), 1, 0)
    return out


def updated(powers, result):
    out = dict(powers)
    for u in result["validator_updates"]:
        address = hashlib.sha256(bytes.fromhex(u["pub_key"])).digest()[:20]
        out[address] = int(u["power"])
    return {k: v for k, v in out.items() if v}


def commit(block, signers):
    last = block["last_commit"]
    if not last["signatures"]:
        # The recorder of the IBC blocks sent no commit to the application.
        return b""
    assert len(last["signatures"]) == len(signers), "last commit size"
    out = num(1, int(last["round"]))
    for sig, (address, power) in zip(last["signatures"], ordered(signers)):
        flag = sig["block_id_flag"]
        assert flag == 1 or bytes.fromhex(sig["validator_address"]) == address
        out += msg(2, msg(1, msg(1, address) + num(3, power)) + num(3, flag))
    return out


def misbehavior(block):
    out = b""
    for e in block["evidence"]["evidence"] or []:
        v = e["value"]
        assert e["type"] == "tendermint/DuplicateVoteEvidence"
        vote = v["vote_a"]
        who = msg(1, bytes.fromhex(vote["validator_address"])) + num(3, int(v["ValidatorPower"]))
        out += msg(3, num(1, 1) + msg(2, who) + num(3, int(vote["height"]))
                   + msg(4, timestamp(v["Timestamp"])) + num(5, int(v["TotalVotingPower"])))
    return out


def finalize(result, signers):
    block = result["block"]
    h = block["header"]
    raw = bytes.fromhex
    txs = [inner(base64.b64decode(tx)) for tx in block["data"]["txs"] or []]
    return msg(20, b"".join(msg(1, tx) for tx in txs) + msg(2, commit(block, signers))
               + misbehavior(block) + msg(4, raw(result["block_id"]["hash"]))
               + num(5, int(h["height"])) + msg(6, timestamp(h["time"]))
               + msg(7, raw(h["next_validators_hash"])) + msg(8, raw(h["proposer_address"]))
               + msg(20, header(h)))


def events(items):
    out = []
    for raw in items:
        e = fields(raw)
        attributes = [fields(a) for a in e.get(2, [])]
        out.append((text(e, 1), [(text(a, 1), text(a, 2), bool(one(a, 3, 0))) for a in attributes]))
    return out


def go_events(items):
    return [(e["type"], [(a["key"], a["value"], a["index"]) for a in e["attributes"]])
            for e in items]


def compare_events(name, got, want):
    got, want = events(got), go_events(want)
    for i, (a, b) in enumerate(zip(got, want)):
        if a != b:
            return [f"{name} event {i}:\n    got {a}\n    go  {b}"]
    if len(got) != len(want):
        longer = max(got, want, key=len)
        return [f"{name} event count {len(got)}, go {len(want)}: "
                f"{longer[min(len(got), len(want))]}"]
    return []


def old_consensus(p):
    """The parameters in the form of the later recordings."""
    out = {"block": {k: str(v) for k, v in p["block"].items()}, "validator": p["validator"],
           "evidence": {k.removesuffix("_ns"): str(v) for k, v in p["evidence"].items()},
           "version": {"app": str(p["version"]["app_version"])}}
    return out


def consensus(raw):
    p = fields(raw)
    block, evidence, validator, version = (fields(one(p, i)) for i in range(1, 5))
    age = fields(one(evidence, 2))
    return {
        "block": {"max_bytes": str(signed(one(block, 1, 0))), "max_gas": str(signed(one(block, 2, 0)))},
        "evidence": {
            "max_age_num_blocks": str(one(evidence, 1, 0)),
            "max_age_duration": str(one(age, 1, 0) * 10**9 + one(age, 2, 0)),
            "max_bytes": str(one(evidence, 3, 0)),
        },
        "validator": {"pub_key_types": [t.decode() for t in validator.get(1, [])]},
        "version": {"app": str(one(version, 1, 0))},
    }


def go_log(log):
    """Go adds the transaction to a panic, which the recordings leave out."""
    head, found, _ = log.partition("\ncaused by transaction:\n")
    return head + ": panic" if found else log


def compare_response(raw, want):
    m = fields(raw)
    every = want.get("events")
    if every is None:
        every = want["begin_block_events"] + [e for t in want["txs"] for e in t["events"]]
        every += want["end_block_events"]
    out = compare_events("block", m.get(1, []), every)
    results = m.get(2, [])
    if len(results) != len(want["txs"]):
        out.append(f"{len(results)} transactions, go {len(want['txs'])}")
    for i, (raw, go) in enumerate(zip(results, want["txs"])):
        r = fields(raw)
        got = {"code": one(r, 1, 0), "codespace": text(r, 8), "gas_wanted": signed(one(r, 5, 0)),
               "gas_used": signed(one(r, 6, 0)), "data": one(r, 2).hex(), "log": go_log(text(r, 3)),
               "info": text(r, 4)}
        out += [f"tx {i} {k}:\n    got {v}\n    go  {go[k]}" for k, v in got.items() if v != go[k]]
        out += compare_events(f"tx {i}", r.get(7, []), go["events"])
    updates = []
    for raw in m.get(3, []):
        u = fields(raw)
        updates.append((one(fields(one(u, 1)), 1).hex().upper(), one(u, 2, 0)))
    go = [(u["pub_key"], int(u["power"])) for u in want["validator_updates"]]
    if updates != go:
        out.append(f"validator updates {updates}, go {go}")
    got, go = consensus(one(m, 4)), want["consensus_param_updates"]
    if "app_version" in go["version"]:
        go = old_consensus(go)
    if got != go:
        out.append(f"consensus params:\n    got {got}\n    go  {go}")
    names = ["propose", "propose_delta", "prevote", "prevote_delta", "precommit",
             "precommit_delta", "commit"]
    names = [f"timeout_{n}" for n in names] + ["delayed_precommit_timeout"]
    times = [fields(one(fields(one(m, 6)), i)) for i in range(1, 9)]
    times = {n: one(t, 1, 0) * 10**9 + one(t, 2, 0) for n, t in zip(names, times)}
    if "timeout_info" in want:
        go = want["timeout_info"]
    else:
        go = {k.removesuffix("_ns"): v for k, v in want["timeouts"].items()}
        times = {k: times[k] for k in go}
    if times != go:
        out.append(f"timeouts:\n    got {times}\n    go  {go}")
    return out


def compare_store(name, got, want):
    out = []
    for key in sorted(got.keys() | want.keys()):
        a, b = got.get(key), want.get(key)
        if a != b:
            show = [v.hex() if v is not None else "(none)" for v in (a, b)]
            out.append(f"store {name} key {key.hex()}:\n    got {show[0]}\n    go  {show[1]}")
    return out


def items(folder):
    """The uncompressed content of a snapshot."""
    chunks = sorted(folder.glob("[0-9]*"), key=lambda p: int(p.name))
    return zlib.decompressobj().decompress(b"".join(p.read_bytes() for p in chunks))


class Recording:
    """One recording, or a chain of them: A+B goes on with B after the last block of A."""

    def __init__(self, names):
        names, *more = names.split("+")
        # The height of a state that Go wrote for state sync.
        names, _, height = names.partition("@")
        self.snapshot = int(height or 0)
        self.chunks = FIXTURES / f"{names}-snapshots/{self.snapshot}/2"
        first, *more = [FIXTURES / name for name in [names, *more]]
        roots = json.loads((first / "store-roots.json").read_text())
        self.second = roots.get("upgrade_height_v2", 0)
        self.first = min(h["height"] for h in roots["heights"])
        self.genesis = None
        start = "kv-handoff.jsonl.gz"
        if self.first == 0:
            self.genesis = json.loads((first / "genesis.json").read_text())
            start = "kv-height-0.jsonl.gz"
        state = {s["store"]: pairs(s["kv"]) for s in lines(first / start)}
        self.roots, self.blocks, self.results = {}, {}, {}
        self.states = {self.first: state}
        # The updates of a block count two heights later.
        base = validators(state["staking"])
        self.signers = {self.first + i: base for i in range(3)}
        if self.genesis:
            self.signers[0] = {}
        for folder in [first, *more]:
            self.load(folder)

    def load(self, folder):
        roots = json.loads((folder / "store-roots.json").read_text())["heights"]
        start = min(h["height"] for h in roots)
        for h in roots:
            known = self.roots.setdefault(h["height"], h)
            if known["app_hash"] != h["app_hash"]:
                sys.exit(f"{folder.name} is not the same chain at height {h['height']}")
        if start not in self.states:
            sys.exit(f"{folder.name} starts at height {start}, not after the last block")
        self.blocks.update((b["height"], b["result"]) for b in lines(folder / "blocks.jsonl.gz"))
        diffs = {}
        for d in lines(folder / "kv-diffs.jsonl.gz"):
            diffs.setdefault(d["height"], []).append(d)
        state = self.states[start]
        for r in sorted(lines(folder / "tx-results.jsonl.gz"), key=lambda r: r["height"]):
            height = r["height"]
            self.results[height] = r
            state = {k: dict(v) for k, v in state.items()}
            for d in diffs.get(height, []):
                store = state.setdefault(d["store"], {})
                store.update(pairs(d["set"]))
                for key in d["delete"]:
                    del store[bytes.fromhex(key)]
            self.states[height] = state
            self.signers[height + 2] = updated(self.signers[height + 1], r)

    def names(self, height):
        # The memory store of the capabilities is in the list with no root.
        return {k for k, root in self.roots[height]["stores"].items() if root}

    def seed(self, height):
        state = self.states[height]
        out = msg(1, b"test") + num(2, height)
        app = int(self.blocks[height + 1]["block"]["header"]["version"]["app"])
        out += num(3, app)
        for name in sorted(self.names(height)):
            kv = state.get(name, {})
            out += msg(4, msg(1, name.encode())
                       + b"".join(msg(2, msg(1, k) + opt(2, v)) for k, v in sorted(kv.items())))
        return msg(1, out)

    def restore(self):
        state = msg(1, str(self.chunks).encode()) + num(2, self.snapshot) + msg(3, b"test")
        state += msg(4, bytes.fromhex(self.roots[self.snapshot]["app_hash"]))
        return msg(5, state) + num(4, self.second)

    def init_chain(self):
        g = self.genesis
        p = g["consensus_params"]
        block, evidence = p["block"], p["evidence"]
        age = int(evidence["max_age_duration"])
        params = msg(1, num(1, int(block["max_bytes"])) + num(2, int(block["max_gas"])))
        params += msg(2, num(1, int(evidence["max_age_num_blocks"]))
                      + msg(2, num(1, age // 10**9) + num(2, age % 10**9))
                      + num(3, int(evidence["max_bytes"])))
        params += msg(3, b"".join(msg(1, t.encode()) for t in p["validator"]["pub_key_types"]))
        params += msg(4, num(1, int(p["version"].get("app_version", 0))))
        return (msg(3, msg(5, msg(1, timestamp(g["genesis_time"])) + msg(2, g["chain_id"].encode())
                           + msg(3, params) + msg(5, json.dumps(g["app_state"]).encode())
                           + num(6, int(g["initial_height"]))))
                + num(4, self.second))

    def compare_roots(self, height, answer):
        """Only for the trees that this program built from genesis."""
        go = self.roots[height]
        got = {text(s, 1): one(s, 2).hex().upper() for s in map(fields, answer.get(6, []))}
        out = [f"root of {name}: {got.get(name)}, go {root}"
               for name, root in sorted(go["stores"].items()) if root and got.get(name) != root]
        found = one(fields(one(fields(one(answer, 1)), 21)), 5).hex().upper()
        if found != go["app_hash"]:
            out.append(f"app hash {found}, go {go['app_hash']}")
        return out

    def run(self, first, last, each, folder=None):
        """Yield the differences of each block."""
        plan = []
        for height in range(first, last + 1):
            if self.snapshot and height == first:
                plan.append(self.restore())
            elif height == 1:
                plan.append(self.init_chain())
            elif each or height == first:
                plan.append(self.seed(height - 1))
            copy = folder and (self.chunks.parent.parent / str(height)).is_dir()
            plan.append(msg(2, finalize(self.blocks[height], self.signers[height - 1]))
                        + num(6, int(bool(copy))))
        run = subprocess.run([HERE.parent / "target/celestia-signed", "kv-replay",
                              *([folder] if folder else [])],
                             input=b"".join(uint(len(p)) + p for p in plan),
                             stdout=subprocess.PIPE, check=False)
        answers, at = [], 0
        while at < len(run.stdout):
            size, at = number(run.stdout, at)
            answers.append(fields(run.stdout[at:at + size]))
            at += size
        answers = iter(answers)
        state = None
        for height in range(first, last + 1):
            if each or height == first:
                start = next(answers, {4: [b"no answer"]})
                if 4 in start:
                    yield height, [text(start, 4)]
                    return
                state = dict(self.states[height - 1]) if height > 1 else {}
            answer = next(answers, {4: [b"no answer"]})
            if 4 in answer:
                yield height, [text(answer, 4)]
                if each:
                    continue
                return
            response = one(fields(one(answer, 1)), 21)
            out = compare_response(response, self.results[height])
            for raw in answer.get(3, []):
                s = fields(raw)
                name = one(s, 1).decode()
                kv = [fields(p) for p in s.get(2, [])]
                state[name] = {one(p, 1): one(p, 2) for p in kv}
            if self.genesis and (first == 1 or self.snapshot) and not each:
                out += self.compare_roots(height, answer)
            ours = Path(folder or ".") / f"data/snapshots/{height}/3"
            theirs = self.chunks.parent.parent / f"{height}/2"
            if folder and theirs.is_dir() and items(ours) != items(theirs):
                out.append("the snapshot has other items")
            names = self.names(height)
            if one(answer, 5, 0) != len(names):
                out.append(f"{one(answer, 5, 0)} stores, go {len(names)}")
            go = self.states[height]
            for name in sorted(names):
                out += compare_store(name, state.get(name, {}), go.get(name, {}))
            yield height, out


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", default=NAMES)
    parser.add_argument("--each", action="store_true")
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--width", type=int, default=600)
    args = parser.parse_args()
    if not FIXTURES.is_dir():
        sys.exit(f"no recordings in {FIXTURES}: set CELESTIA_REPLAYS to a celestia-rs checkout")
    failed = 0
    for spec in args.names:
        name, _, span = spec.partition(":")
        restart = args.restart or name.startswith("restart/")
        recording = Recording(name.removeprefix("restart/"))
        first, _, last = span.partition("-")
        first = int(first) if first else (recording.snapshot or recording.first) + 1
        last = int(last) if last else first if span else max(recording.results)
        with tempfile.TemporaryDirectory() as folder:
            folder = folder if restart else None
            for height, found in recording.run(first, last, args.each, folder):
                print(f"{name} {height}: {'ok' if not found else f'{len(found)} differences'}")
                failed += bool(found)
                for line in "\n".join(found).splitlines():
                    print("  " + line[:args.width])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
