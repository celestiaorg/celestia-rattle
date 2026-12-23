"""A spoke leaves after height two. Only the full committee can authorize commits."""

import signal
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from commit_vectors import exe
from follow_peer import node, wait
from live_votes import verify_commits
from participants import setup
from protocol import fields, frame, frames, msg, num, oracle


def run(path, enable, departures, stalled=False):
    nodes, init, _, _ = setup(path, 4, enable)
    keys = sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    # The next proposer leaves, forcing a nil round before the next block.
    order = [0, 2, 1, 3]
    absent = {2, 3} if departures == 2 else {2}

    def launch(rejoin):
        with ExitStack() as stack:
            relay = None
            procs = []
            for i in order:
                home, log = nodes[keys[i]]
                endpoint = "--round-port=0" if i == 0 else f"--round-peer={relay}"
                stop = 8 if rejoin else 2 if i in absent and not stalled else 6
                extra = ["--round-timeout-ms=1800"] if i == 0 and stalled else []
                proc, addr = stack.enter_context(
                    node(
                        log,
                        init,
                        f"--validator={home}",
                        "--block-ms=400" if stalled else "--block-ms=150",
                        *extra,
                        f"--stop-height={stop}",
                        endpoint,
                    )
                )
                if i == 0:
                    relay = proc.stderr.readline().decode().strip()
                procs.append((i, proc, addr))
            if stalled and not rejoin:
                # The relay may finish its own commit before a spoke.
                # Pause each signer only after its log reached height two.
                for i, proc, addr in procs:
                    if i in absent:
                        wait(addr, 2)
                        proc.send_signal(signal.SIGSTOP)
            for i, proc, _ in procs:
                if stalled and not rejoin and i in absent:
                    assert proc.poll() is None
                    continue
                failed = not rejoin and departures == 2 and i not in absent
                code = proc.wait(timeout=20)
                error = proc.stderr.read()
                assert code == (2 if failed else 0), (i, error)
                if failed:
                    assert b"missing block majority" in error, error

    launch(False)
    tip = 6 if departures == 1 else 2
    history = nodes[keys[0]][1].read_bytes()
    rows = list(frames(history))
    assert len(rows) == tip + 1
    for i, key in enumerate(keys):
        limit = 2 if i in absent else tip
        assert nodes[key][1].read_bytes() == b"".join(map(frame, rows[: limit + 1]))
    if departures == 2:
        print("No decision with half the power after disconnect", enable)
        return
    launch(True)
    verify(nodes, keys, init, enable, 6)


def live(path, enable):
    nodes, init, _, _ = setup(path, 4, enable)
    keys = sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    with ExitStack() as stack:
        relay = http = None
        processes = []
        for i in [0, 2, 1, 3, 2]:
            returning = len(processes) == 4
            if returning:
                assert processes[1].wait(timeout=12) == 0
                wait(http, 4)
            home, log = nodes[keys[i]]
            endpoint = "--round-port=0" if i == 0 else f"--round-peer={relay}"
            stop = 2 if i == 2 and not returning else 8
            proc, addr = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    "--block-ms=300",
                    f"--stop-height={stop}",
                    endpoint,
                )
            )
            if i == 0:
                http = addr
                relay = proc.stderr.readline().decode().strip()
            processes.append(proc)
        for proc in processes:
            assert proc.wait(timeout=20) == 0, proc.stderr.read()
    verify(nodes, keys, init, enable, None)


def nonvoting(path, enable):
    nodes, init, _, _ = setup(path, 4, enable)
    keys = sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    chain = dict(fields(next(fields(init))[1]))[2]
    home = path / "relay"
    key = check_output([exe, "validator-init", home, chain])
    initial = (home / "state").read_bytes()
    nodes.pop(keys[2])
    nodes[key] = (home, path / "relay-log")
    with ExitStack() as stack:
        processes = []
        relay = None
        for k in (key, keys[0], keys[1], keys[3]):
            home, log = nodes[k]
            endpoint = "--round-port=0" if k == key else f"--round-peer={relay}"
            proc, _ = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    "--block-ms=100",
                    "--round-size=3",
                    "--stop-height=8",
                    endpoint,
                )
            )
            if k == key:
                relay = proc.stderr.readline().decode().strip()
            processes.append(proc)
        for proc in processes:
            assert proc.wait(timeout=20) == 0, proc.stderr.read()
    assert (nodes[key][0] / "state").read_bytes() == initial
    verify(nodes, keys, init, enable, 8, missing_from=1)


def verify(nodes, keys, init, enable, missing_until, missing_from=3):
    history = nodes[keys[0]][1].read_bytes()
    assert all(log.read_bytes() == history for _, log in nodes.values())
    members = [
        msg(1, sha256(k).digest()[:20]) + msg(2, msg(1, k)) + num(3, 2) for k in keys
    ]
    committee = b"".join(msg(1, v) for v in members) + msg(2, members[0])
    blocks = []
    absent = []
    for h, row in enumerate(list(frames(history))[1:], 1):
        decision = dict(fields(dict(fields(row))[7]))
        signatures = [dict(fields(v))[1] for k, v in fields(decision[2]) if k == 4]
        if signatures == [2, 2, 1, 2]:
            absent.append(h)
        else:
            assert signatures == [2] * 4, signatures
        assert (3 in decision) == bool(enable and h >= enable)
        if h == 3:
            assert dict(fields(decision[2]))[2] == 1
        blocks.append(
            frame(msg(1, decision[1]) + msg(2, committee) + msg(3, decision[2]))
        )
    assert len(blocks) == 8
    if missing_until is None:
        assert 4 <= absent[-1] < 8
        missing_until = absent[-1]
    assert absent == list(range(missing_from, missing_until + 1)), absent
    verify_commits(list(frames(history))[1:], [committee] * len(blocks), enable)
    calls = frames(check_output(["target/nodestore_oracle"], input=b"".join(blocks)))
    expected = oracle(
        frame(init)
        + b"".join(frame(p) + frame(f) + frame(msg(11)) for p, f in zip(calls, calls))
    )
    assert list(frames(check_output([exe, "observe-chain"], input=history))) == [
        r for _, r, _ in expected
    ]
    print("Disconnect, nil round and restart matched Rust", enable)


if __name__ == "__main__":
    for enable in (0, 2):
        for count in (1, 2):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), enable, count, stalled=True)
        with TemporaryDirectory() as tmp:
            nonvoting(Path(tmp), enable)
        with TemporaryDirectory() as tmp:
            live(Path(tmp), enable)
        for count in (1, 2):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), enable, count)
