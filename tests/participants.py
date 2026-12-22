"""Run four isolated round-zero voters, with a restart and a missing vote."""

from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from subprocess import PIPE, Popen, check_output
from tempfile import TemporaryDirectory

from apply_chain import address, ec, encode, exe, genesis, history, sign
from observer_stream import exchange
from protocol import fields, frame, frames, msg, num, oracle


def setup(path, n, enable, public_keys=None, make_tx=None):
    chain = dict(fields(next(fields(history("empty")[0]))[1]))[2]
    keys = {}
    signers = []
    for i in range(n):
        home = path / f"key{i}"
        pub = (
            public_keys[i]
            if public_keys
            else check_output([exe, "validator-init", home, chain])
        )
        addr = sha256(pub).digest()[:20]
        keys[pub] = (home, path / f"log{i}")
        sender = ec.generate_private_key(ec.SECP256K1())
        signers.append(sender)
        raw, _, time = genesis(pub, address(sender), addr)
        obj = dict(fields(next(fields(raw))[1]))
        g = json.loads(obj[5])
        if i == 0:
            base = g
            continue
        for section, field in [
            ("slashing", "signing_infos"),
            ("staking", "validators"),
            ("staking", "delegations"),
        ]:
            base[section][field].extend(g[section][field])
        # Add the validator's self-delegation to the bonded pool.
        base["bank"]["balances"][-1]["coins"][0]["amount"] = str((i + 1) * 2000000)
        supply = base["bank"]["supply"][0]
        supply["amount"] = str(int(supply["amount"]) + 2000000)
    obj[5] = json.dumps(base).encode()
    cp = dict(fields(obj[3]))
    cp[5] = num(1, enable)
    obj[3] = encode(cp)
    if make_tx:
        tx = make_tx(signers[0], address(signers[0]), chain)
    else:
        tx = sign(
            signers[0],
            address(signers[0]),
            seq=0,
            chain=chain,
            account=2,
            fee_amount=1200,
        )
    return keys, msg(5, encode(obj)), time, tx


def check(path, enable):
    keys, init, time, tx = setup(path, 4, enable)
    out = []
    records = []
    with ExitStack() as stack:
        nodes = {}

        def start(k):
            home, log = keys[k]
            p = stack.enter_context(
                Popen(
                    [exe, "observe-stream", log, f"--validator={home}"],
                    stdin=PIPE,
                    stdout=PIPE,
                    stderr=PIPE,
                    bufsize=0,
                )
            )
            stack.callback(p.kill)
            nodes[k] = p
            try:
                reply = exchange(p, init)[0]
            except Exception:
                print(p.stderr.readline())
                raise
            if not out:
                out.append(reply)
            assert reply == out[0], reply[:130]

        for k in keys:
            start(k)
        leaders = set()
        for h in range(1, 7):
            time[1] += 1
            stamp = encode(time)

            def step(k, stage, data=b"", error=False):
                raw = msg(9, num(1, h) + num(2, stage) + msg(3, stamp) + data)
                reply = exchange(nodes[k], raw)[0]
                r = dict(fields(reply))
                assert (15 in r) == error, (h, stage, r.get(15))
                return r

            current = [step(k, 0)[2] for k in keys]
            assert len(set(current)) == 1
            committee = current[0]
            proposer = dict(fields(dict(fields(dict(fields(committee))[2]))[2]))[1]
            leaders.add(proposer)
            other = next(k for k in keys if k != proposer)
            step(other, 32, error=True)
            if h == 2:
                for p in nodes.values():
                    exchange(p, msg(2, tx))
            proposal = step(proposer, 32)
            block = proposal[2]
            assert (tx in block) == (h == 2)
            offer = msg(4, block) + msg(5, proposal[1])
            step(other, 1, offer[:-1] + bytes([offer[-1] ^ 1]), True)
            votes = {k: step(k, 1, offer)[1] for k in keys}
            if h == 2:
                nodes[other].kill()
                nodes[other].wait()
                start(other)
                assert step(other, 1, offer)[1] == votes[other]
            prevotes = [msg(6, v) for v in votes.values()]
            short = offer + b"".join(prevotes[:2])
            step(other, 2, short, True)
            step(other, 2, short + prevotes[0], True)
            enough = offer + b"".join(prevotes[:3])
            commits = [step(k, 2, enough)[1] for k in keys]
            if h == 4:
                nodes[proposer].kill()
                nodes[proposer].wait()
                start(proposer)
                assert step(proposer, 32) == proposal
                assert (
                    step(proposer, 2, enough)[1] == commits[list(keys).index(proposer)]
                )
            final = msg(4, block)
            step(other, 3, final + b"".join(msg(6, v) for v in commits[:2]), True)
            use = commits[:3] if h == 3 else commits
            decisions = [
                step(k, 3, final + b"".join(msg(6, v) for v in use if v)) for k in keys
            ]
            assert decisions.count(decisions[0]) == 4
            d = decisions[0]
            assert (3 in d) == bool(enable and h >= enable)
            decision = msg(1, d[1]) + msg(2, d[2]) + (msg(3, d[3]) if 3 in d else b"")
            records.append(frame(msg(1, block) + msg(2, committee) + msg(3, d[2])))
            replies = [exchange(p, msg(7, decision), 3) for p in nodes.values()]
            assert replies.count(replies[0]) == 4
            out.extend(replies[0])
        assert len(leaders) == 4
    calls = frames(check_output(["target/nodestore_oracle"], input=b"".join(records)))
    expected = oracle(
        frame(init)
        + b"".join(frame(p) + frame(f) + frame(msg(11)) for p, f in zip(calls, calls))
    )
    assert out == [r for _, r, _ in expected]
    print(enable, len(out), "ABCI responses from four validators matched Rust")


if __name__ == "__main__":
    for enable in [0, 2]:
        with TemporaryDirectory() as tmp:
            check(Path(tmp), enable)
