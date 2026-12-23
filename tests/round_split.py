"""Resume a live group with different persisted votes in the same round."""

from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from apply_chain import encode
from follow_peer import node
from live_votes import verify_history
from observer_stream import exchange, receive
from participants import setup
from protocol import fields, frames, msg, num


def run(path, enable, case):
    keys, init, stamp, _ = setup(path, 4, enable)
    order = sorted(keys, key=lambda k: sha256(k).digest()[:20])
    replay = case in ("recipient", "duplicates")
    active = (1, 2, 3) if replay else (1, 0, 2, 3)
    stamp[1] += 1
    with ExitStack() as stack:
        group = []
        for key in order:
            home, log = keys[key]
            proc, _ = stack.enter_context(node(log, init, f"--validator={home}"))
            receive(proc)
            group.append(proc)

        def step(i, stage, proposal=None, votes=()):
            q = num(1, 1) + num(2, stage) + msg(3, encode(stamp))
            if proposal:
                q += msg(4, proposal[2]) + msg(5, proposal[1])
            q += b"".join(msg(6, v) for v in votes)
            reply = dict(fields(exchange(group[i], msg(9, q))[0]))
            assert 15 not in reply, reply.get(15)
            return reply

        committee = step(0, 0)[2]
        if replay:
            offer = step(0, 32)
            # Only a spoke has the proposal in the first scenario. In
            # the other, the relay and both spokes have identical copies.
            for i in active if case == "duplicates" else (2,):
                step(i, 1, offer)
                assert dict(fields(step(i, 0)[8])) == offer
        elif case == "proposer":
            step(0, 4)
        elif case == "precommit":
            offer = step(0, 32)
            votes = [step(i, 1, offer)[1] for i in range(3)]
            nil = step(3, 4)[1]
            for i in [1, 2]:
                step(i, 5, votes=votes[:2] + [nil])
        else:
            step(3, 4)
            if case == "split":
                step(1, 4)
    with ExitStack() as stack:
        procs = []
        relay = None
        for i in active:
            home, log = keys[order[i]]
            endpoint = "--round-port=0" if relay is None else f"--round-peer={relay}"
            proc, _ = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    endpoint,
                    f"--round-size={len(active)}",
                    "--block-ms=120",
                    "--stop-height=2",
                )
            )
            if relay is None:
                relay = proc.stderr.readline().decode().strip()
            procs.append(proc)
        codes = [p.wait(timeout=15) for p in procs]
        assert codes == [0] * len(active), [
            (code, p.stderr.read()) for p, code in zip(procs, codes)
        ]
    logs = [keys[order[i]][1].read_bytes() for i in active]
    assert logs.count(logs[0]) == len(active)
    rows = list(frames(logs[0]))[1:]
    assert len(rows) == 2
    verify_history(init, rows, [committee] * 2, enable)
    for i, row in enumerate(rows):
        d = dict(fields(dict(fields(row))[7]))
        expected = 1 if i == 0 and case != "late" and not replay else 0
        assert dict(fields(d[2])).get(2, 0) == expected
        if replay and i == 0:
            assert d[1] == offer[2]
            assert [dict(fields(v))[1] for k, v in fields(d[2]) if k == 4] == [
                1,
                2,
                2,
                2,
            ]
    print(case, enable, "resumed votes and decisions matched Rust")


if __name__ == "__main__":
    for enable in (0, 1):
        for case in (
            "late",
            "split",
            "proposer",
            "precommit",
            "recipient",
            "duplicates",
        ):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), enable, case)
