"""Finish governance proposals of app version 9 after the upgrade to version 10.

The receiver of a remote router was free text in version 9. Version 10 cannot
decode a proposal with other text than an address, and marks it as failed.
"""

import json
import os
from base64 import b64decode, b64encode
from hashlib import sha256
from pathlib import Path
from subprocess import PIPE, run
from tempfile import TemporaryDirectory

from commit_vectors import exe
from cryptography.hazmat.primitives.asymmetric import ec
from go_vectors import RECORDS, text
from protocol import fields, frame, frames, msg, num
from signed_check import address, bech32, public, sign
from signed_redelegation import history
from signed_registration import register
from signed_rewards import operator
from signed_spend import any_msg, coin

GOV = bech32(sha256(b"gov").digest()[:20])
POWER = 10**19
START = 1_700_000_000
UPGRADE = 6


def requests():
    records = history("v9-empty")
    init = dict(fields(next(fields(records[0]))[1]))
    g = json.loads(init[5])
    key = ec.derive_private_key(7, ec.SECP256K1())
    a = address(key)
    entry = dict(g["auth"]["accounts"][0], address=a.decode(), pub_key=None)
    g["auth"]["accounts"].append(entry | {"account_number": "2", "sequence": "1"})
    coins = [{"denom": "utia", "amount": str(POWER + 10**8)}]
    g["bank"]["balances"].append({"address": a.decode(), "coins": coins})
    supply = g["bank"]["supply"][0]
    supply["amount"] = str(int(supply["amount"]) + POWER + 10**8)
    g["gov"]["params"]["min_deposit"][0]["amount"] = "1000"
    g["gov"]["params"] |= {"voting_period": "100s", "max_deposit_period": "100s"}

    def tx(seq, *items):
        return sign(
            key,
            a,
            seq=seq,
            account=2,
            chain=b"test",
            messages=items,
            gas=900000,
            fee_amount=20000,
        )

    # The only validator is an account of this test.
    genesis = g["genutil"]["gen_txs"][0]
    item = genesis["body"]["messages"][0]
    item["validator_address"] = operator(a).decode()
    item["value"]["amount"] = str(POWER)
    genesis["body"]["timeout_height"] = "2"
    info = genesis["auth_info"]["signer_infos"][0]
    info["public_key"]["key"] = b64encode(public(key)).decode()
    info["sequence"] = "1"
    create = register(
        a,
        b64decode(item["pubkey"]["key"]),
        amount=str(POWER).encode(),
        minimum=item["min_self_delegation"].encode(),
        name=item["description"]["moniker"].encode(),
        commission=(10, 20, 1),
    )
    signed = sign(
        key,
        a,
        seq=1,
        account=0,
        chain=b"test",
        timeout=2,
        memo=genesis["body"]["memo"].encode(),
        messages=[create],
        fee_amount=int(genesis["auth_info"]["fee"]["amount"][0]["amount"]),
        gas=int(genesis["auth_info"]["fee"]["gas_limit"]),
    )
    genesis["signatures"] = [b64encode(dict(fields(signed))[3]).decode()]
    params = b"".join(msg(k, v) for k, v in fields(init[3]) if k != 4)
    first = msg(1, init[1]) + msg(2, b"test") + msg(3, params + msg(4, num(1, 9)))
    first += msg(5, json.dumps(g).encode()) + num(6, init[6])

    def route(receiver):
        router = num(1, 9) + msg(2, receiver) + msg(3, b"1")
        token = msg(1, GOV) + msg(2, b"0x" + b"00" * 32) + msg(3, router)
        return any_msg(b"/hyperlane.warp.v1.MsgEnrollRemoteRouter", token)

    def submit(receiver, deposit):
        body = msg(1, route(receiver)) + msg(2, coin(deposit)) + msg(3, a)
        body += msg(4, b"m") + msg(5, b"t") + msg(6, b"s")
        return any_msg(b"/cosmos.gov.v1.MsgSubmitProposal", body)

    signal = msg(1, operator(a)) + num(2, 10)
    signal = any_msg(b"/celestia.signal.v1.MsgSignalVersion", signal)
    upgrade = any_msg(b"/celestia.signal.v1.MsgTryUpgrade", msg(1, a))
    vote = any_msg(b"/cosmos.gov.v1.MsgVote", num(1, 1) + msg(2, a) + num(3, 1))
    deposit = lambda i, n: any_msg(
        b"/cosmos.gov.v1.MsgDeposit", num(1, i) + msg(2, a) + msg(3, coin(n))
    )
    cancel = lambda i: any_msg(
        b"/cosmos.gov.v1.MsgCancelProposal", num(1, i) + msg(2, a)
    )
    blocks = {
        2: [
            tx(2, submit(b"router", 1000), vote),
            tx(3, submit(b"", 1000)),
            tx(4, submit(b"0x" + b"1A" * 32, 1000)),
            tx(5, submit(b"0x12", 10)),
            tx(6, signal, upgrade),
        ],
        # The new version cannot read some of the proposals.
        UPGRADE
        + 1: [
            tx(7, deposit(4, 5)),
            tx(8, cancel(4)),
            tx(9, vote),
            tx(10, deposit(2, 5)),
            tx(11, cancel(2)),
            tx(12, submit(b"router", 1000)),
            tx(13, submit(b"0x12", 1000)),
        ],
    }
    header = [
        (k, v) for k, v in fields(next(fields(records[1]))[1]) if k not in (1, 5, 6)
    ]
    rest = b"".join(msg(k, v) if isinstance(v, bytes) else num(k, v) for k, v in header)
    out = [msg(5, first)]
    for h in range(1, UPGRADE + 4):
        now = START + h + (200 if h >= UPGRADE + 2 else 0)
        body = b"".join(msg(1, t) for t in blocks.get(h, []))
        out += [msg(20, body + rest + num(5, h) + msg(6, num(1, now))), msg(11)]
        if h > UPGRADE:
            for i in range(1, 5):
                query = (
                    msg(1, num(1, i))
                    + msg(2, b"/cosmos.gov.v1.Query/Proposal")
                    + num(3, h)
                )
                out.append(msg(6, query))
    return out


def reply(raw):
    """Keep the parts that matter as text."""
    kind, body = next(fields(raw))
    if kind == 21:
        body = [*fields(body)]
        events = sha256(b"".join(v for k, v in body if k == 1)).hexdigest()[:16]
        txs = [dict(fields(v)) for k, v in body if k == 2]
        rows = [[t.get(1, 0), t.get(6, 0), text(t.get(3, b""))] for t in txs]
        return [dict(body)[5].hex(), events, *rows]
    if kind == 7:
        d = dict(fields(body))
        return [d.get(1, 0), text(d.get(3, b"")), d.get(7, b"").hex()]
    return kind if kind != 1 else ["exception", text(dict(fields(body))[1])[:200]]


def call(command, sent, **env):
    raw = b"".join(map(frame, sent))
    out = run(command, input=raw, stdout=PIPE, env=os.environ | env, check=False).stdout
    return [reply(r) for r in frames(out)]


if __name__ == "__main__":
    path = RECORDS / "upgrade-proposals.json"
    sent = requests()
    if folder := os.getenv("GO_ORACLES"):
        # The binary of each version runs its own blocks on a shared database.
        # The old binary writes the upgrade height to disk before it stops.
        cut = 1 + 2 * (UPGRADE - 1)
        with TemporaryDirectory() as db:
            want = call([Path(folder) / "go-v9"], sent[: cut + 1], ORACLE_DB=db)[:cut]
            want += call([Path(folder) / "go-v10"], sent[cut:], ORACLE_DB=db)
        path.write_text(json.dumps(want, indent=0) + "\n")
    want = json.loads(path.read_text())
    got = call([exe, "abci-signed"], sent)
    for i, (x, y) in enumerate(zip(want, got, strict=False)):
        assert x == y, (i, x, y)
    assert len(want) == len(got) == len(sent), (len(want), len(got), len(sent))
    print("upgrade proposals", len(want), "replies")
