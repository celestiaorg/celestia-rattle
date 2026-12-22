"""Replay signed decisions with unequal power, absent validators and nil votes."""

import json
from hashlib import sha256
from subprocess import check_output, run

import observer_pool
import observer_stream
from apply_chain import encode, genesis
from commit_vectors import exe
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from observe_chain import packet_trace
from protocol import fields, frame, frames, msg, num, oracle
from signed_check import address, bech32


def setup():
    keys = {}
    powers = [4, 3, 3, 2]
    for index, power in enumerate(powers):
        key = ed25519.Ed25519PrivateKey.generate()
        pk = key.public_key().public_bytes_raw()
        addr = sha256(pk).digest()[:20]
        keys[addr] = key
        owner = address(ec.generate_private_key(ec.SECP256K1()))
        request, _, _ = genesis(pk, owner, addr)
        body = dict(fields(next(fields(request))[1]))
        g = json.loads(body[5])
        if not index:
            state = g
            init = body
        else:
            state["slashing"]["signing_infos"] += g["slashing"]["signing_infos"]
            acct = g["auth"]["accounts"][-1]
            acct["account_number"] = str(index + 2)
            state["auth"]["accounts"].append(acct)
            state["staking"]["validators"] += g["staking"]["validators"]
            state["staking"]["delegations"] += g["staking"]["delegations"]
            state["bank"]["balances"].append(g["bank"]["balances"][-2])
        validator = state["staking"]["validators"][-1]
        validator["tokens"] = str(power * 10**6)
        shares = validator["tokens"] + ".000000000000000000"
        validator["delegator_shares"] = shares
        state["staking"]["delegations"][-1]["shares"] = shares
    pool = bech32(sha256(b"bonded_tokens_pool").digest()[:20]).decode()
    for balance in state["bank"]["balances"]:
        if balance["address"] == pool:
            balance["coins"][0]["amount"] = str(sum(powers) * 10**6)
    coin = state["bank"]["supply"][0]
    coin["amount"] = str(
        int(coin["amount"]) + (sum(powers) + 2 * len(powers) - 4) * 10**6
    )
    init[5] = json.dumps(state).encode()
    return msg(5, encode(init)), keys


def main():
    init, keys = setup()
    reply = oracle(frame(init))[0][1]
    assert next(fields(reply))[0] == 6, reply[:120]
    states = frame(next(fields(init))[1]) + frame(next(fields(reply))[1])
    records = b""
    traces = frame(init)
    wire = frame(init)
    for height in range(1, 5):
        snapshot = list(
            frames(check_output(["target/nodestore_oracle", "--state"], input=states))
        )[-1]
        state = dict(fields(snapshot))
        vals = state[7]
        members = [dict(fields(v)) for tag, v in fields(vals) if tag == 1]
        assert [v[3] for v in members] == [4, 3, 3, 2]
        proposer = dict(fields(dict(fields(vals))[2]))[1]
        q = msg(1, proposer)
        _, _, block = frames(
            check_output([exe, "propose-chain"], input=frame(init) + frame(q) + records)
        )
        header = dict(fields(block))[1]
        h = dict(fields(header))
        bh = check_output([exe, "consensus", "header"], input=header)
        assert len(block) < 65536
        bid = msg(1, bh) + msg(2, num(1, 1) + msg(2, sha256(b"\0" + block).digest()))
        part = next(
            frames(
                check_output(
                    [exe, "consensus", "parts"],
                    input=frame(num(1, 65536) + msg(2, block)),
                )
            )
        )
        stamp = num(1, dict(fields(h[4]))[1] + 1)
        pos = b"\x11" + height.to_bytes(8, "little")
        prop = num(4, 2**64 - 1) + msg(5, bid) + msg(6, stamp)
        doc = num(1, 32) + pos + prop + msg(7, h[2])
        proposal = (
            num(1, 32) + num(2, height) + prop + msg(7, keys[proposer].sign(frame(doc)))
        )
        common = [
            num(1, 10**9),
            msg(4, proposal),
            msg(5, dict(fields(part))[2]) + num(6, height),
        ]

        def vote(
            index,
            kind,
            empty=False,
            *,
            members=members,
            pos=pos,
            bid=bid,
            stamp=stamp,
            h=h,
            height=height,
        ):
            addr = members[index][1]
            doc = (
                num(1, kind)
                + pos
                + (b"" if empty else msg(4, bid))
                + msg(5, stamp)
                + msg(6, h[2])
            )
            signature = keys[addr].sign(frame(doc))
            raw = (
                num(1, kind)
                + num(2, height)
                + msg(4, msg(2) if empty else bid)
                + msg(5, stamp)
                + msg(6, addr)
                + num(7, index)
                + msg(8, signature)
            )
            return msg(2, raw), num(1, 3 if empty else 2) + msg(2, addr) + msg(
                3, stamp
            ) + msg(4, signature)

        def trace(events, stamp=stamp):
            return frame(
                num(3, dict(fields(stamp))[1]) + b"".join(msg(8, e) for e in events)
            )

        if height == 1:
            exact = common + [vote(i, 2)[0] for i in [1, 2, 3, 3, 3]]
            forged = vote(0, 2)[0]
            forged = forged[:-1] + bytes([forged[-1] ^ 1])
            for invalid in (exact, exact + [vote(0, 2, True)[0]], exact + [forged]):
                result = run(
                    [exe, "observe-chain"],
                    input=traces + trace(invalid),
                    check=False,
                    capture_output=True,
                )
                assert (
                    result.returncode == 2
                    and b"no complete block decision" in result.stderr
                ), result.stderr
        absent = 1 + height % 2
        voters = [i for i in range(4) if i != absent]
        events = common + [vote(i, 1)[0] for i in voters]
        if height % 2:
            events.append(vote(absent, 2, True)[0])
        events.extend(vote(i, 2)[0] for i in reversed(voters))
        if height == 1:
            conflict = packet_trace(height, trace(events), claim_nil=True)
            result = run(
                [exe, "observe-chain"],
                input=traces + conflict,
                check=False,
                capture_output=True,
            )
            assert (
                result.returncode == 2
                and not result.stdout
                and b"conflicting peer claim" in result.stderr
            )
        commit = num(1, height) + msg(3, bid)
        for i in range(4):
            if i == absent and height % 2 == 0:
                sig = num(1, 1) + msg(3, num(1, 2**64 - 62135596800))
            else:
                sig = vote(i, 2, i == absent)[1]
            commit += msg(4, sig)
        records += frame(msg(1, block) + msg(2, vals) + msg(3, commit))
        requests = frames(check_output(["target/nodestore_oracle"], input=records))
        rows = oracle(
            frame(init)
            + b"".join(
                frame(p) + frame(f) + frame(msg(11)) for p, f in zip(requests, requests)
            )
        )
        expected = b"".join(frame(result) for _, result, _ in rows)
        traces += trace(events)
        wire += packet_trace(height, trace(events))
        for data in (traces, wire):
            assert check_output([exe, "observe-chain"], input=data) == expected, height
        final = next(fields(rows[-2][1]))[1]
        states += frame(bid) + frame(header) + frame(final)
    observer_stream.compare(wire, records)
    observer_pool.compare(
        init,
        [frame(t) for t in list(frames(wire))[1:]],
        [frame(r) for r in frames(records)],
    )
    print(
        "4 weighted commits matched, exact two-thirds rejected with duplicates and nil votes"
    )


if __name__ == "__main__":
    main()
