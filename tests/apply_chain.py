"""Compare block-derived requests and execute a chain without supplied ABCI state."""

import json
from base64 import b64encode
from hashlib import sha256
from subprocess import check_output, run

from commit_vectors import corpus, exe
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from import_grants import when
from linked_blocks import payload
from protocol import fields, frame, frames, msg, num, oracle
from signed_check import address, bech32, sign
from signed_gas import blobs
from signed_redelegation import history, values
from signed_rewards import operator
from test import cli
from test_payment import sample


def encode(d):
    return b"".join(
        (msg if isinstance(v, bytes) else num)(k, v) for k, v in sorted(d.items())
    )


def real(net):
    cases = corpus("ctypes/real-blocks-" + net)["blocks"]
    raw = b"".join(frame(payload(c)) for c in cases)
    h = dict(fields(dict(fields(bytes.fromhex(cases[0]["block"])))[1]))
    expected = check_output(["target/nodestore_oracle"], input=raw)
    actual = check_output([exe, "block-requests", h[2].decode(), h[8].hex()], input=raw)
    for i, (a, b) in enumerate(zip(frames(actual), frames(expected), strict=True)):
        assert a == b, (i, len(a), len(b))
    print(net, len(cases), "signed blocks matched nodestore")


def genesis(pk, a):
    records = history("empty")
    init = dict(fields(next(fields(records[0]))[1]))
    h = dict(fields(dict(fields(next(fields(records[1]))[1]))[20]))
    g = json.loads(init[5])
    original = g["genutil"]["gen_txs"].pop()["body"]["messages"][0]
    op = operator(a).decode()
    cons = operator(bech32(sha256(pk).digest()[:20]), b"celestiavalcons").decode()
    g["slashing"]["signing_infos"] = [
        {
            "address": cons,
            "validator_signing_info": {
                "address": cons,
                "start_height": "0",
                "index_offset": "0",
                "jailed_until": when(0),
                "missed_blocks_counter": "0",
                "tombstoned": False,
            },
        }
    ]
    g["auth"]["accounts"].append(
        dict(
            g["auth"]["accounts"][0],
            address=a.decode(),
            pub_key=None,
            account_number="2",
            sequence="0",
        )
    )
    g["staking"].update(
        validators=[
            {
                "operator_address": op,
                "consensus_pubkey": dict(
                    original["pubkey"], key=b64encode(pk).decode()
                ),
                "jailed": False,
                "status": "BOND_STATUS_BONDED",
                "tokens": "2000000",
                "delegator_shares": "2000000.000000000000000000",
                "description": {"moniker": "solo"},
                "unbonding_height": "0",
                "unbonding_time": when(0),
                "commission": {
                    "commission_rates": original["commission"],
                    "update_time": when(0),
                },
                "min_self_delegation": "1",
                "unbonding_on_hold_ref_count": "0",
                "unbonding_ids": [],
            }
        ],
        delegations=[
            {
                "delegator_address": a.decode(),
                "validator_address": op,
                "shares": "2000000.000000000000000000",
            }
        ],
    )
    for addr in [a, bech32(sha256(b"bonded_tokens_pool").digest()[:20])]:
        g["bank"]["balances"].append(
            {
                "address": addr.decode(),
                "coins": [{"amount": "2000000", "denom": "utia"}],
            }
        )
    coin = g["bank"]["supply"][0]
    coin["amount"] = str(int(coin["amount"]) + 4000000)
    init[5] = json.dumps(g).encode()
    return msg(5, encode(init)), h, dict(fields(init[1]))


def synthetic():
    key = ed25519.Ed25519PrivateKey.generate()
    pk = key.public_key().public_bytes_raw()
    addr = sha256(pk).digest()[:20]
    sender = ec.generate_private_key(ec.SECP256K1())
    a = address(sender)
    init, h, time = genesis(pk, a)
    reply = oracle(frame(init))[0][1]
    assert next(fields(reply))[0] == 6, reply[:200]
    resp = dict(fields(next(fields(reply))[1]))
    val = msg(1, addr) + msg(2, msg(1, pk)) + num(3, 2)
    vals = msg(1, val) + msg(2, val)
    root = check_output([exe, "consensus", "validator_set"], input=vals)
    empty = sha256(b"").digest()
    h.update(
        {
            5: msg(2),
            6: empty,
            8: root,
            9: root,
            11: resp[3],
            12: empty,
            13: empty,
            14: addr,
        }
    )
    last = msg(3, msg(2))
    raw = b""

    def tx(seq, messages=None):
        return sign(
            sender,
            a,
            seq=seq,
            account=2,
            chain=h[2],
            fee_amount=1200,
            messages=messages,
        )

    blob = (
        msg(1, tx(1, [blobs(a, 1)]))
        + msg(2, dict(fields(sample(1)))[2])
        + msg(3, b"BLOB")
    )
    for height, txs in enumerate([[], [tx(0)], [blob], [], [tx(2)], []], 1):
        ods = cli("construct", 128, 64, data=b"".join(map(frame, txs)))
        h.update({3: height, 4: encode(time), 7: cli("hash", data=ods)})
        d = (
            b"".join(msg(1, t) for t in txs)
            + num(5, int((len(ods) // 512) ** 0.5))
            + msg(6, h[7])
        )
        time[1] += 1
        stamp = encode(time)

        def signed(header, evidence=b"", *, d=d, last=last, stamp=stamp, height=height):
            block = msg(1, encode(header)) + msg(2, d) + msg(3, evidence) + msg(4, last)
            bh = check_output([exe, "consensus", "header"], input=encode(header))
            assert len(block) < 65536
            bid = msg(1, bh) + msg(
                2, num(1, 1) + msg(2, sha256(b"\x00" + block).digest())
            )
            doc = (
                b"\x08\x02\x11"
                + height.to_bytes(8, "little")
                + msg(4, bid)
                + msg(5, stamp)
                + msg(6, h[2])
            )
            sig = (
                num(1, 2) + msg(2, addr) + msg(3, stamp) + msg(4, key.sign(frame(doc)))
            )
            commit = num(1, height) + msg(3, bid) + msg(4, sig)
            return (
                frame(msg(1, block) + msg(2, vals) + msg(3, commit)),
                bid,
                sig,
                commit,
            )

        def reject(header, reason, ev=b"", *, raw=raw):
            record = signed(header, ev)[0]
            bad = run(
                [exe, "apply-chain"],
                input=frame(init) + raw + record,
                check=False,
                capture_output=True,
            )
            assert bad.returncode == 2 and reason in bad.stderr and not bad.stdout, (
                bad.stderr
            )

        if height == 1:
            reject(h | {4: stamp}, b"genesis time")
            reject(h | {1: num(1, 11) + num(2, 9)}, b"consensus version")
            first_time = h[4]
        if height == 4:
            reject(h | {11: bytes(32)}, b"application commitment")
            reject(h | {12: bytes(32)}, b"transaction result root")
            reject(h | {9: bytes(32)}, b"validator set")

            def vote(n, first_time=first_time):
                target = msg(1, bytes([n]) * 32) + msg(2, num(1, 1) + msg(2, bytes(32)))
                body = msg(4, target) + msg(5, first_time)
                doc = b"\x08\x02\x11" + (1).to_bytes(8, "little") + body + msg(6, h[2])
                return (
                    num(1, 2)
                    + num(2, 1)
                    + body
                    + msg(6, addr)
                    + msg(8, key.sign(frame(doc)))
                )

            votes = msg(1, vote(1)) + msg(2, vote(2)) + num(3, 2) + num(4, 2)
            for at, n, reason in [
                (stamp, 1, b"invalid block evidence"),
                (first_time, 2, b"repeated block evidence"),
            ]:
                item = votes + msg(5, at)
                leaf = sha256(b"\x00" + item).digest()
                evroot = leaf if n == 1 else sha256(b"\x01" + leaf * 2).digest()
                reject(h | {13: evroot}, reason, msg(1, msg(1, item)) * n)
        record, bid, sig, last = signed(h)
        raw += record
        requests = frames(check_output(["target/nodestore_oracle"], input=raw))
        stream = frame(init) + b"".join(
            frame(p) + frame(f) + frame(msg(11)) for p, f in zip(requests, requests)
        )
        rows = oracle(stream)
        assert dict(fields(next(fields(rows[-3][1]))[1]))[1] == 1, height
        final = next(fields(rows[-2][1]))[1]
        results = values(final, 2)
        assert len(results) == len(txs), (height, final[:110], len(results), len(txs))
        result = empty
        if results:
            assert not dict(fields(results[0])).get(1), results[0][:120]
            result = sha256(
                b"\x00"
                + encode({k: v for k, v in fields(results[0]) if k in (1, 2, 5, 6)})
            ).digest()
        h.update(
            {
                5: bid,
                6: sha256(b"\x00" + sig).digest(),
                11: dict(fields(final))[5],
                12: result,
            }
        )
        actual = check_output([exe, "apply-chain"], input=frame(init) + raw)
        assert actual == b"".join(frame(reply) for _, reply, _ in rows), height
    bad = run(
        [exe, "apply-chain"],
        input=frame(init) + raw[:-1] + bytes([raw[-1] ^ 1]),
        check=False,
        capture_output=True,
    )
    assert bad.returncode == 2 and not bad.stdout
    print("six signed blocks matched all SDK replies and rejected a changed commit")


if __name__ == "__main__":
    for n in ("empty", "blob"):
        real(n)
    synthetic()
