"""Verify live duplicate-vote admission through proposal and ABCI commit."""

import json
from base64 import b64encode
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from apply_chain import exe, encode, ed25519
from participants import setup
from broadcast_commit import rpc
from follow_peer import node
from observer_stream import receive, exchange
from protocol import fields, frames, frame, msg, num, oracle


def when(raw):
    t = dict(fields(raw))
    return (
        datetime.fromtimestamp(t[1], timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        + f".{t.get(2, 0):09d}Z"
    )


def vote(raw):
    v = dict(fields(raw))
    bid = dict(fields(v[4]))
    part = dict(fields(bid[2]))
    return dict(
        type=v[1],
        height=str(v[2]),
        round=0,
        block_id=dict(hash=bid[1].hex(), parts=dict(total=part[1], hash=part[2].hex())),
        timestamp=when(v[5]),
        validator_address=v[6].hex(),
        validator_index=v.get(7, 0),
        signature=b64encode(v[8]).decode(),
    )


def decision(rec):
    r = dict(fields(rec))
    return msg(7, msg(1, r[1]) + msg(2, r[3]))


def scenario(path):
    keys = [ed25519.Ed25519PrivateKey.generate() for _ in range(4)]
    pubs = [k.public_key().public_bytes_raw() for k in keys]
    _, init, time, _ = setup(path, 4, 0, pubs)
    pairs = sorted((sha256(p).digest()[:20], p, k) for p, k in zip(pubs, keys))
    vals = [msg(1, a) + msg(2, msg(1, p)) + num(3, 2) for a, p, k in pairs]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])

    def draft(data):
        return list(
            frames(check_output([exe, "observe-stream"], input=data + frame(msg(4))))
        )[-1]

    def signed(block, absent=False):
        header = dict(fields(block))[1]
        h = dict(fields(header))
        bh = check_output([exe, "consensus", "header"], input=header)
        bid = msg(1, bh) + msg(2, num(1, 1) + msg(2, sha256(b"\x00" + block).digest()))
        time[1] += 1
        stamp = encode(time)
        doc = (
            b"\x08\x02\x11"
            + h[3].to_bytes(8, "little")
            + msg(4, bid)
            + msg(5, stamp)
            + msg(6, h[2])
        )
        commit = num(1, h[3]) + msg(3, bid)
        for a, _, k in pairs:
            if absent and a == pairs[-1][0]:
                commit += msg(4, num(1, 1) + msg(3, num(1, (-62135596800) % (1 << 64))))
                continue
            commit += msg(
                4, num(1, 2) + msg(2, a) + msg(3, stamp) + msg(4, k.sign(frame(doc)))
            )
        return msg(1, block) + msg(2, committee) + msg(3, commit)

    first = draft(frame(init))
    h = dict(fields(dict(fields(first))[1]))

    def conflicting(n):
        target = msg(1, bytes([n]) * 32) + msg(2, num(1, 1) + msg(2, bytes(32)))
        body = msg(4, target) + msg(5, h[4])
        doc = b"\x08\x02\x11" + (1).to_bytes(8, "little") + body + msg(6, h[2])
        a, _, k = pairs[0]
        return num(1, 2) + num(2, 1) + body + msg(6, a) + msg(8, k.sign(frame(doc)))

    single = (
        msg(1, conflicting(1))
        + msg(2, conflicting(2))
        + num(3, 8)
        + num(4, 2)
        + msg(5, h[4])
    )
    first_record = signed(first)
    history = frame(first_record)
    prefix = frame(init) + frame(decision(first_record))
    evidence = msg(1, msg(1, single))
    draft_ev = list(
        frames(
            check_output(
                [exe, "observe-stream"], input=prefix + frame(msg(4, msg(3, evidence)))
            )
        )
    )[-1]
    record = signed(draft_ev)
    calls = frames(check_output(["target/nodestore_oracle"], input=history))
    stream = frame(init) + b"".join(map(frame, calls)) + frame(msg(11))
    e = dict(fields(single))
    body = dict(
        vote_a=vote(e[1]),
        vote_b=vote(e[2]),
        Timestamp=when(e[5]),
        TotalVotingPower=str(e[3]),
        ValidatorPower=str(e[4]),
    )
    evidence = dict(type="tendermint/DuplicateVoteEvidence", value=body)
    digest = check_output(
        ["target/rpc_oracle", "--evidence-hash"], input=json.dumps(evidence).encode()
    )
    assert digest == sha256(single).digest()
    expected = dict(hash=b64encode(digest).decode())
    req = list(
        frames(check_output(["target/nodestore_oracle"], input=history + frame(record)))
    )[-2:]
    reference = [
        a for _, a, _ in oracle(stream + b"".join(map(frame, req + [msg(11)])))
    ][-3:]
    with TemporaryDirectory() as tmp:
        log = Path(tmp) / "observer"
        log.write_bytes(
            frame(init) + b"".join(frame(decision(r)) for r in frames(history))
        )
        snapshot = Path(f"{log}.evidence")
        for phase in ("admit", "recover", "committed"):
            restart = phase == "committed"
            if restart:
                assert not snapshot.exists()
                # A crash after log sync can leave the pre-commit snapshot.
                snapshot.write_bytes(saved)
            with node(log, init) as (server, peer):
                receive(server)

                def submit(value):
                    request = dict(id=9, method="broadcast_evidence", params=[value])
                    return json.loads(rpc(peer, json.dumps(request).encode()))

                if phase == "recover":
                    assert exchange(server, msg(4), 3)[-1] == dict(fields(record))[1]
                if phase == "admit":
                    assert "error" in submit(
                        evidence | dict(value=body | dict(ValidatorPower="3"))
                    )
                    assert "error" in submit(
                        evidence
                        | dict(
                            value=body
                            | dict(
                                vote_a=body["vote_a"]
                                | dict(signature=b64encode(bytes(64)).decode())
                            )
                        )
                    )
                    assert not dict(fields(exchange(server, msg(4), 3)[-1]))[3]
                for _ in range(2):
                    got = submit(evidence)
                    assert got.get("result") == expected, got
                if phase == "admit":
                    saved = snapshot.read_bytes()
                    assert saved[32:] == msg(1, msg(1, single))
                    continue
                if not restart:
                    draft = exchange(server, msg(4), 3)[-1]
                    assert draft == dict(fields(record))[1]
                    try:
                        assert exchange(server, decision(record), 3) == reference
                    except TypeError:
                        raise AssertionError(server.stderr.read())
                assert not dict(fields(exchange(server, msg(4), 3)[-1]))[3]
                assert not snapshot.exists()
        other = Path(tmp) / "multiple"
        other.write_bytes(prefix)
        with node(other, init) as (server, peer):
            receive(server)
            for n in (2, 3):
                reply = submit(
                    evidence | dict(value=body | dict(vote_b=vote(conflicting(n))))
                )
                assert "result" in reply, reply
            draft = exchange(server, msg(4), 3)[-1]
            assert len(list(fields(dict(fields(draft))[3]))) == 2
        with node(other, init) as (server, peer):
            receive(server)
            assert exchange(server, msg(4), 3)[-1] == draft
        # Peer evidence and the durable queue both use EvidenceList.
        # Sign a conflicting header at the same height with the same set.
        changed = dict(fields(first))
        changed[1] = encode(h | {14: pairs[1][0]})
        competing = dict(fields(signed(encode(changed), absent=True)))
        signed_header = msg(1, changed[1]) + msg(2, competing[3])
        conflict = msg(1, signed_header) + msg(2, committee)
        attack = msg(1, conflict) + num(2, 1)
        attack += b"".join(msg(3, v) for v in vals[:-1]) + num(4, 8) + msg(5, h[4])
        light = Path(tmp) / "light"
        light.write_bytes(prefix)
        pending = Path(f"{light}.evidence")

        def install(raw):
            batch = msg(1, msg(2, raw))
            pending.write_bytes(sha256(batch).digest() + batch)

        install(attack.replace(num(4, 8) + msg(5, h[4]), num(4, 7) + msg(5, h[4])))
        try:
            with node(light, init):
                raise RuntimeError("accepted incorrect voting power")
        except AssertionError as err:
            assert "invalid light client evidence" in str(err), err
        install(attack)
        with node(light, init) as (server, peer):
            receive(server)
            draft = exchange(server, msg(4), 3)[-1]
            assert dict(fields(draft))[3] == msg(1, msg(2, attack))
            rec = signed(draft)
            calls = list(
                frames(
                    check_output(
                        ["target/nodestore_oracle"], input=history + frame(rec)
                    )
                )
            )[-2:]
            expected = oracle(stream + b"".join(map(frame, calls + [msg(11)])))[-3:]
            try:
                assert exchange(server, decision(rec), 3) == [r for _, r, _ in expected]
            except TypeError:
                raise AssertionError(server.stderr.read())
            assert not pending.exists()
        snapshot.write_bytes(saved[:-1])
        try:
            with node(log, init):
                raise RuntimeError("accepted corrupt evidence snapshot")
        except AssertionError as err:
            assert "corrupt evidence snapshot" in str(err), err
    print(
        "Rust evidence hash, proposal, ABCI execution, duplicate suppression and restart matched"
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        scenario(Path(tmp))
