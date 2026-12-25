"""Recover quorum without restarting the two validators that stayed online."""

from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from select import select
from tempfile import TemporaryDirectory

from follow_peer import node
from live_votes import verify_history
from participants import setup
from mesh_roster import roster
from protocol import fields, frames, msg, num


def run(path, enable, proposer_leaves, mesh=False):
    nodes, init, _, _ = setup(path, 4, enable)
    keys = sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    # Validator two proposes at height three. Cover both a checkpointed
    # proposal and a checkpointed nil prevote before the group reforms.
    absent = (2 if proposer_leaves else 1, 3)
    if mesh:
        endpoints = roster(path / "mesh", list(nodes.values()))
    with ExitStack() as stack:

        def start(i, end):
            home, log = nodes[keys[i]]
            endpoint = "--round-port=0" if i == 0 else f"--round-peer={relay}"
            proc, _ = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    *(endpoints[home] if mesh else [endpoint]),
                    "--block-ms=150",
                    "--round-reconnect-ms=5000",
                    f"--stop-height={end}",
                )
            )
            return proc

        hub = start(0, 6)
        relay = hub.stderr.readline().decode().strip()
        live = [hub]
        offline = []
        for i in range(1, 4):
            if i in absent:
                offline.append(start(i, 2))
            else:
                live.append(start(i, 6))
        for proc in offline:
            assert proc.wait(timeout=15) == 0, proc.stderr.read()
        assert select([hub.stderr], [], [], 12)[0]
        line = hub.stderr.readline()
        assert b"round regroup at height 3 after missing block majority" in line, line
        assert all(proc.poll() is None for proc in live)
        assert all(
            len(list(frames(log.read_bytes()))) == 3 for _, log in nodes.values()
        )
        live.extend(start(i, 6) for i in absent)
        for proc in live:
            assert proc.wait(timeout=18) == 0, proc.stderr.read()

    data = nodes[keys[0]][1].read_bytes()
    assert all(log.read_bytes() == data for _, log in nodes.values())
    rows = list(frames(data))[1:]
    assert len(rows) == 6
    third = dict(fields(dict(fields(rows[2]))[7]))
    assert dict(fields(third[2])).get(2, 0) == int(proposer_leaves)
    vals = [
        msg(1, sha256(k).digest()[:20]) + msg(2, msg(1, k)) + num(3, 2) for k in keys
    ]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
    verify_history(init, rows, [committee] * 6, enable)
    print(
        "Mesh" if mesh else "Relay",
        "recovered half-power outage, Rust matched, extensions",
        enable,
        "proposer offline",
        proposer_leaves,
    )


if __name__ == "__main__":
    for enable in (0, 2):
        for leaves in (False, True):
            for mesh in (True, False):
                with TemporaryDirectory() as tmp:
                    run(Path(tmp), enable, leaves, mesh)
