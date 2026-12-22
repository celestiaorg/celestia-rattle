"""Compare block-derived requests and execute a chain without supplied ABCI state."""

import json
from base64 import b64encode
from hashlib import new, sha256
from subprocess import check_output, run

import observe_chain
import observer_pool
import observer_stream
import store_blocks
from commit_vectors import corpus, exe
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, utils
from import_grants import when
from linked_blocks import payload
from protocol import fields, frame, frames, msg, num, oracle
from signed_check import address, bech32, public, sign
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
    expected = check_output(["target/nodestore_oracle", "--store"], input=raw)
    actual = check_output([exe, "block-store", h[2].decode(), h[8].hex()], input=raw)
    assert actual == expected
    store_blocks.check(actual, raw)
    print(
        net,
        len(cases),
        "signed blocks and",
        len(list(frames(actual))) // 2,
        "database entries matched nodestore",
    )


def genesis(pk, a, consensus_addr):
    records = history("empty")
    init = dict(fields(next(fields(records[0]))[1]))
    h = dict(fields(dict(fields(next(fields(records[1]))[1]))[20]))
    g = json.loads(init[5])
    original = g["genutil"]["gen_txs"].pop()["body"]["messages"][0]
    op = operator(a).decode()
    if len(pk) == 33:
        original["pubkey"]["@type"] = "/cosmos.crypto.secp256k1.PubKey"
        cp = dict(fields(init[3]))
        cp[3] += msg(1, b"secp256k1")
        init[3] = encode(cp)
    cons = operator(bech32(consensus_addr), b"celestiavalcons").decode()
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


def synthetic(activate=0, secp=False, observe=None):
    if secp:
        key = ec.generate_private_key(ec.SECP256K1())
        pk = public(key)
        addr = new("ripemd160", sha256(pk).digest()).digest()

        def signature_for(doc):
            r, s = utils.decode_dss_signature(key.sign(doc, ec.ECDSA(hashes.SHA256())))
            return r.to_bytes(32, "big") + min(s, key.curve.group_order - s).to_bytes(
                32, "big"
            )
    else:
        key = ed25519.Ed25519PrivateKey.generate()
        pk = key.public_key().public_bytes_raw()
        addr = sha256(pk).digest()[:20]
        signature_for = key.sign
    sender = ec.generate_private_key(ec.SECP256K1())
    a = address(sender)
    init, h, time = genesis(pk, a, addr)
    if activate:
        body = dict(fields(next(fields(init))[1]))
        cp = dict(fields(body[3]))
        cp[5] = num(1, activate)
        body[3] = encode(cp)
        init = msg(5, encode(body))
    reply = oracle(frame(init))[0][1]
    states = frame(next(fields(init))[1]) + frame(next(fields(reply))[1])
    assert next(fields(reply))[0] == 6, reply[:200]
    resp = dict(fields(next(fields(reply))[1]))
    val = msg(1, addr) + msg(2, msg(2 if secp else 1, pk)) + num(3, 2)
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
    stored = b""
    traces = []
    extensions = {}
    stream = frame(init)
    params = dict(fields(dict(fields(next(fields(init))[1]))[3]))
    maximum = dict(fields(params[1]))[1]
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
                num(1, 2)
                + msg(2, addr)
                + msg(3, stamp)
                + msg(4, signature_for(frame(doc)))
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
                    + msg(8, signature_for(frame(doc)))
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
        previous = last
        record, bid, sig, last = signed(h)
        traces.append(observe_chain.trace(record, signature_for, activate))
        candidates = [*txs, b"invalid", *txs]
        q = msg(1, addr) + b"".join(msg(2, t) for t in candidates)
        extra = b""
        if activate and height > activate:
            payload = b"extension" if height % 2 else b""
            doc = (
                (msg(1, payload) if payload else b"")
                + b"\x11"
                + (height - 1).to_bytes(8, "little")
                + msg(4, h[2])
            )
            signature = signature_for(frame(doc))
            q += msg(4, msg(1, payload) + msg(2, signature))
            extended = dict(fields(previous))
            extended[4] += (msg(5, payload) if payload else b"") + msg(6, signature)
            extensions[height - 1] = encode(extended)
            extra = msg(6, encode(extended)) + num(7, activate)
            bad = run(
                [exe, "propose-chain"],
                input=frame(init) + frame(q[:-1] + bytes([q[-1] ^ 1])) + raw,
                capture_output=True,
                check=False,
            )
            assert (
                bad.returncode == 2
                and b"extension signature" in bad.stderr
                and not bad.stdout
            ), bad.stderr
        simulated = check_output(
            [exe, "propose-chain"], input=frame(init) + frame(q) + raw
        )
        request, reply, block = frames(simulated)
        rec = next(frames(record))
        pre = rec + b"".join(msg(4, t) for t in candidates) + num(5, maximum) + extra
        expected = list(
            frames(check_output(["target/nodestore_oracle"], input=raw + frame(pre)))
        )[-1]
        assert request == expected, (height, len(request), len(expected))
        assert reply == oracle(stream + frame(expected))[-1][1]
        known = dict(fields(rec))[1]
        assert block == known, (
            height,
            len(block),
            len(known),
            [k for k, v in fields(block) if v != dict(fields(known)).get(k)],
        )
        if height == 4:
            single = votes + msg(5, first_time)
            ev = msg(1, msg(1, single))
            evrec = next(
                frames(signed(h | {13: sha256(b"\x00" + single).digest()}, ev)[0])
            )
            expected_ev = list(
                frames(
                    check_output(
                        ["target/nodestore_oracle"],
                        input=raw + frame(evrec + pre[len(rec) :]),
                    )
                )
            )[-1]
            req_ev, reply_ev, block_ev = frames(
                check_output(
                    [exe, "propose-chain"],
                    input=frame(init) + frame(q + msg(3, ev)) + raw,
                )
            )
            assert req_ev == expected_ev
            assert reply_ev == oracle(stream + frame(expected_ev))[-1][1]
            assert block_ev == dict(fields(evrec))[1]
        raw += record
        requests = frames(check_output(["target/nodestore_oracle"], input=raw))
        stream = frame(init) + b"".join(
            frame(p) + frame(f) + frame(msg(11)) for p, f in zip(requests, requests)
        )
        rows = oracle(stream)
        assert dict(fields(next(fields(rows[-3][1]))[1]))[1] == 1, height
        final = next(fields(rows[-2][1]))[1]
        stored += frame(rec + msg(8, final))
        if height == 6:
            archive = check_output([exe, "store-chain"], input=frame(init) + raw)
            assert archive == check_output(
                ["target/nodestore_oracle", "--store"], input=stored
            )
            assert sum(k.startswith(b"TH:") for k in list(frames(archive))[::2]) == 3
        states += frame(bid) + frame(encode(h)) + frame(final)
        rust_states = check_output(["target/nodestore_oracle", "--state"], input=states)
        if height == 6:
            blocks, db = frames(
                check_output([exe, "node-store"], input=frame(init) + raw)
            )
            assert blocks == archive and db == check_output(
                ["target/nodestore_oracle", "--state", "save"], input=states
            )
            store_blocks.prune(archive, stored, list(frames(rust_states))[-1])
            store_blocks.recovery(init, blocks, db, states, stream)
            if activate:
                from round_rpc import extension

                extension(blocks, db, stream, h[2], last, signature_for)
        assert (
            check_output([exe, "state-chain"], input=frame(init) + raw) == rust_states
        )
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
    if observe:
        return observe(init, traces, actual, stored)
    observe_chain.compare(init, traces, actual)
    indexed = observe_chain.compare_stores(init, traces, stored, states)
    observer_pool.compare(init, traces, indexed)
    observer_stream.compare(frame(init)+b''.join(traces),raw)
    store_blocks.synchronize(init, stored, states, extensions)
    bad = run(
        [exe, "apply-chain"],
        input=frame(init) + raw[:-1] + bytes([raw[-1] ^ 1]),
        check=False,
        capture_output=True,
    )
    assert bad.returncode == 2 and not bad.stdout
    print(
        f"secp={secp}, extension activation {activate}, seven proposals and six signed blocks matched"
    )


if __name__ == "__main__":
    for n in ("empty", "blob"):
        real(n)
    synthetic()
    synthetic(2)
    synthetic(2, True)
