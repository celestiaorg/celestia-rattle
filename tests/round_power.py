"""Check unequal voting power around the strict two-thirds boundary."""

import json
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from apply_chain import encode
from commit_vectors import exe
from follow_peer import node
from live_votes import verify_commits
from participants import setup
from protocol import fields, frame, frames, msg, num, oracle


def run(path, power, include_large, enable):
    nodes, init, _, _ = setup(path, 4, enable)
    large = next(iter(nodes))
    rest = sorted(set(nodes) - {large}, key=lambda k: sha256(k).digest()[:20])
    active = [large, rest[0]] if include_large else rest
    weight = power + 2 if include_large else 6
    quorum = weight * 3 > (power + 6) * 2
    obj = dict(fields(next(fields(init))[1]))
    g = json.loads(obj[5])
    stake = g["staking"]
    amount = str(power * 1000000)
    shares = amount + ".000000000000000000"
    stake["validators"][0].update(tokens=amount, delegator_shares=shares)
    stake["delegations"][0]["shares"] = shares
    for coin in (g["bank"]["balances"][-1]["coins"][0], g["bank"]["supply"][0]):
        coin["amount"] = str(int(coin["amount"]) + (power - 2) * 1000000)
    obj[5] = json.dumps(g).encode()
    init = msg(5, encode(obj))
    vals = [
        msg(1, sha256(k).digest()[:20])
        + msg(2, msg(1, k))
        + num(3, power if k == large else 2)
        for k in [large, *rest]
    ]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
    with ExitStack() as stack:
        relay = None
        procs = []
        for key in active:
            home, log = nodes[key]
            endpoint = "--round-port=0" if relay is None else f"--round-peer={relay}"
            proc, _ = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    endpoint,
                    f"--round-size={len(active)}",
                    "--block-ms=100",
                    "--stop-height=4",
                )
            )
            if relay is None:
                relay = proc.stderr.readline().decode().strip()
            procs.append(proc)
        codes = [p.wait(timeout=15) for p in procs]
        assert all(c == (0 if quorum else 2) for c in codes), [
            (c, p.stderr.read()) for c, p in zip(codes, procs)
        ]
    logs = [nodes[k][1].read_bytes() for k in active]
    assert all(log == logs[0] for log in logs)
    if quorum:
        rows = list(frames(logs[0]))[1:]
        assert len(rows) == 4
        verify_commits(rows, [committee] * 4, enable)
        batch = b""
        for row in rows:
            d = dict(fields(dict(fields(row))[7]))
            batch += frame(msg(1, d[1]) + msg(2, committee) + msg(3, d[2]))
        calls = frames(check_output(["target/nodestore_oracle"], input=batch))
        expected = oracle(
            frame(init)
            + b"".join(
                frame(p) + frame(f) + frame(msg(11)) for p, f in zip(calls, calls)
            )
        )
        assert list(frames(check_output([exe, "observe-chain"], input=logs[0]))) == [
            r for _, r, _ in expected
        ]
    else:
        assert logs[0] == frame(init)
        root = check_output([exe, "consensus", "validator_set"], input=committee)
        req = (
            msg(1, obj[2])
            + num(2, 1)
            + msg(5, committee)
            + msg(6, root)
            + num(7, enable)
        )
        for k in active:
            vote = dict(fields((nodes[k][0] / "state").read_bytes()))[3]
            assert dict(fields(vote))[1] == 1
            req += msg(8, num(1, 2) + msg(4, k.hex().encode()) + msg(5, vote))
        report = check_output(
            ["target/nodestore_oracle", "--height-votes"], input=frame(req)
        )
        assert (
            check_output([exe, "consensus", "height-votes"], input=frame(req)) == report
        )
        last = [
            dict(fields(step)) for k, step in fields(next(frames(report))) if k == 1
        ][-1]
        assert last[6] == weight and not last.get(7) and not last.get(9)
    print(
        weight, "of", power + 6, "quorum", quorum, "extensions", enable, "matched Rust"
    )


if __name__ == "__main__":
    for enable in (0, 2):
        for power, include in ((6, True), (7, True), (7, False)):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), power, include, enable)
