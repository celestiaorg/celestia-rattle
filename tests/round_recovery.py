"""Restart a validator group with one signer ahead after a nil quorum."""

from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from apply_chain import encode
from commit_vectors import exe
from follow_peer import node
from observer_stream import receive, exchange
from participants import setup
from protocol import fields, frame, frames, msg, num, oracle


def run(path, leader):
    keys, init, time, _ = setup(path, 4, 1)
    order = sorted(keys, key=lambda key: sha256(key).digest()[:20])
    time[1] += 1
    with ExitStack() as stack:
        group = []
        for k in order:
            home, log = keys[k]
            proc, _ = stack.enter_context(node(log, init, f"--validator={home}"))
            receive(proc)
            group.append(proc)

        def step(i, stage, votes=(), r=0):
            q = num(1, 1) + num(2, stage) + msg(3, encode(time)) + num(7, r)
            q += b"".join(msg(6, v) for v in votes)
            response = dict(fields(exchange(group[i], msg(9, q))[0]))
            assert 15 not in response, response.get(15)
            return response

        committee = step(0, 0)[2]
        prevotes = [step(i, 4)[1] for i in range(4)]
        commits = [step(i, 5, prevotes)[1] for i in range(4)]
        # Only the next proposer persists the transition and draft.
        step(1, 6, commits)
        offer = step(1, 32, r=1)
        assert step(1, 0)[4] == 1 and 4 not in step(0, 0)

    if leader:
        order[0], order[1] = order[1], order[0]
    with ExitStack() as stack:
        peers = []
        for i, key in enumerate(order):
            home, log = keys[key]
            endpoint = f"--round-peer={relay}" if i else "--round-port=0"
            proc, _ = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    endpoint,
                    "--block-ms=150",
                    "--stop-height=2",
                )
            )
            if i == 0:
                relay = proc.stderr.readline().decode().strip()
            peers.append(proc)
        for p in peers:
            assert p.wait(timeout=15) == 0, p.stderr.read()
    logs = [log.read_bytes() for _, log in keys.values()]
    assert logs.count(logs[0]) == 4
    records = []
    for h, raw in enumerate(list(frames(logs[0]))[1:], 1):
        d = dict(fields(dict(fields(raw))[7]))
        if h == 1:
            assert d[1] == offer[2] and dict(fields(d[2]))[2] == 1
        records.append(frame(msg(1, d[1]) + msg(2, committee) + msg(3, d[2])))
    assert len(records) == 2
    calls = frames(check_output(["target/nodestore_oracle"], input=b"".join(records)))
    answers = oracle(
        frame(init)
        + b"".join(frame(p) + frame(f) + frame(msg(11)) for p, f in zip(calls, calls))
    )
    assert list(frames(check_output([exe, "observe-chain"], input=logs[0]))) == [
        r for _, r, _ in answers
    ]
    print(
        "Recovered round one from",
        "relay" if leader else "spoke",
        "and matched Rust through height two",
    )


if __name__ == "__main__":
    for leader in (False, True):
        with TemporaryDirectory() as tmp:
            run(Path(tmp), leader)
