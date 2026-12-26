"""Governance proposals of generated messages, executed and compared with Go.

The reason for a failure is part of the state, so it must equal the text of Go.
See message_fuzz.py for the options. Go puts a memory address in the reason if
the deposit period of new governance parameters is not positive, so a seed that
makes such a proposal has no reproducible result.
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

import message_fuzz as fuzz
from message_fuzz import GOV, TYPES, Generator, address, any_msg, coin, ec, outcomes
from commit_vectors import exe
from go_vectors import RECORDS
import proven_state
from protocol import fields, frame, msg, num
from signed_check import sign
from signed_redelegation import history

SUBMIT = b"/cosmos.gov.v1.MsgSubmitProposal"


def genesis(version, count):
    """Take the chain of message_fuzz, with short and easy votes."""
    configure = proven_state.genesis

    def patched(g, *rest):
        configure(g, *rest)
        p = g["gov"]["params"]
        p["min_deposit"][0]["amount"] = "1000"
        p["voting_period"] = "2s"
        p["expedited_voting_period"] = "1s"
        p["quorum"] = "0.000001000000000000"

    proven_state.genesis = patched
    requests, _ = fuzz.scenario(0, version, count, "MsgVote$")
    proven_state.genesis = configure
    return requests[0]


def scenario(seed, version, count, pattern=""):
    records = history("v9-empty" if version == 9 else "empty")
    init = dict(fields(next(fields(records[0]))[1]))
    gentx = json.loads(init[5])["genutil"]["gen_txs"][0]["body"]["messages"][0]
    validator = gentx["validator_address"].encode()
    keys = [ec.derive_private_key(1000 + i, ec.SECP256K1()) for i in range(count + 2)]
    users = [address(k) for k in keys]
    make = Generator(seed, version, users[:2], validator)
    types = [i for i in make.types if re.search(pattern, TYPES[i][0])]

    def tx(i, item, seq=0):
        return sign(
            keys[i],
            users[i],
            seq=seq,
            account=2 + i,
            chain=init[2],
            messages=[item],
            gas=900000,
            fee_amount=10000,
        )

    def submit(i, item, deposit):
        body = msg(1, item) + msg(2, coin(deposit)) + msg(3, users[i])
        return tx(i, any_msg(SUBMIT, body + msg(5, b"t") + msg(6, b"s")))

    stake = msg(1, users[0]) + msg(2, validator) + msg(3, coin(200000))
    names, proposals = [], []
    for i in range(count):
        ty = make.pick(*types)
        names.append(TYPES[ty][0])
        item = any_msg(b"/" + names[-1].encode(), make.message(ty, GOV))
        proposals.append(submit(i + 2, item, 1000))
    votes = [
        tx(0, any_msg(b"/cosmos.gov.v1.MsgVote", vote), 1 + i)
        for i in range(count)
        for vote in [num(1, i + 1) + msg(2, users[0]) + num(3, 1)]
    ]
    # An open proposal with a large deposit lets the module spend coins and
    # still refund the others. Go stops when it cannot refund a deposit.
    pay = msg(1, GOV) + msg(2, GOV) + msg(3, coin(1))
    votes.append(submit(1, any_msg(b"/cosmos.bank.v1beta1.MsgSend", pay), 800000))
    first = tx(0, any_msg(b"/cosmos.staking.v1beta1.MsgDelegate", stake))
    requests = [genesis(version, count)]
    for h, txs in enumerate([[first], proposals, votes]):
        header = next(fields(records[2 * h + 1]))[1]
        requests += [msg(20, b"".join(msg(1, t) for t in txs) + header), msg(11)]
    return requests, ["stake", *names, *["vote"] * count, "idle"]


def check(version, seed, count, pattern="", path=None):
    requests, names = scenario(seed, version, count, pattern)
    digest = sha256(b"".join(map(frame, requests))).hexdigest()
    if folder := os.getenv("GO_ORACLES"):
        want = outcomes([Path(folder) / f"go-v{version}"], requests)
        want["input"] = digest
        if path:
            text = json.dumps(want, separators=(",", ":")).replace("],", "],\n")
            path.write_text(text + "\n")
    if path:
        want = json.loads(path.read_text())
        assert want["input"] == digest, "stale fixture"
    got = outcomes([exe, "abci-signed"], requests)
    pairs = [*zip(names, want["rows"], got["rows"], strict=True)]
    failures = [(i, *p) for i, p in enumerate(pairs) if p[1] != p[2]]
    passed = sum(r[0] == 0 for r in want["rows"][1 : count + 1])
    print(f"v{version} seed {seed}: {passed} proposals")
    assert not failures, "\n".join(map(str, failures[:12]))
    assert want["hashes"] == got["hashes"], (want["hashes"], got["hashes"])


if __name__ == "__main__":
    for v in (9, 10, 11):
        if len(sys.argv) > 1:
            count = int(sys.argv[2]) if len(sys.argv) > 2 else 300
            check(v, int(sys.argv[1]), count, *sys.argv[3:4])
        else:
            check(v, v, 300, path=RECORDS / f"proposal-fuzz-v{v}.json")
