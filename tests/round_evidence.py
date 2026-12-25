"""A validator submits evidence three links away from the next proposer."""

from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from apply_chain import ed25519, exe, history
from broadcast_commit import rpc
from follow_peer import node, wait
from live_evidence import vote, when
from live_votes import verify_history
from mesh_roster import roster
from participants import setup
from protocol import fields, frame, frames, msg, num


def block(row):
    return dict(fields(dict(fields(dict(fields(row))[7]))[1]))


def run(path, mesh, enable):
    chain = dict(fields(next(fields(history("empty")[0]))[1]))[2]
    pubs = [
        check_output([exe, "validator-init", path / f"key{i}", chain]) for i in range(4)
    ]
    key = ed25519.Ed25519PrivateKey.generate()
    offender = key.public_key().public_bytes_raw()
    nodes, init, _, _ = setup(path, 5, enable, pubs + [offender])
    members = sorted((sha256(k).digest()[:20], k) for k in nodes)
    vals = [msg(1, a) + msg(2, msg(1, p)) + num(3, 2) for a, p in members]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
    active = [nodes[k] for a, k in members if k != offender]
    # Height two starts at committee slot one even if height one skipped a proposer.
    proposer = next(nodes[k] for _, k in members[1:] if k != offender)
    active.remove(proposer)
    active.append(proposer)
    if mesh:
        endpoints = roster(path / "roster", active, line=True)
    else:
        active[0], active[1] = active[1], active[0]
    with ExitStack() as stack:
        peers = []
        for i, (home, log) in enumerate(active):
            args = (
                endpoints[home]
                if mesh
                else [
                    "--round-size=4",
                    "--round-port=0" if not i else f"--round-peer={relay}",
                ]
            )
            proc, http = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    *args,
                    "--block-ms=850",
                    "--stop-height=2",
                )
            )
            peers.append(proc)
            if not i and not mesh:
                relay = proc.stderr.readline().decode().strip()
            if i == (0 if mesh else 1):
                sender, source = http, log
        wait(sender, 1)
        h = dict(fields(block(list(frames(source.read_bytes()))[1])[1]))
        addr = sha256(offender).digest()[:20]
        index = members.index((addr, offender))

        def conflict(n):
            bid = msg(1, bytes([n]) * 32) + msg(2, num(1, 1) + msg(2, bytes(32)))
            body = msg(4, bid) + msg(5, h[4])
            doc = b"\x08\x02\x11" + (1).to_bytes(8, "little") + body + msg(6, chain)
            return (
                num(1, 2)
                + num(2, 1)
                + body
                + msg(6, addr)
                + (num(7, index) if index else b"")
                + msg(8, key.sign(frame(doc)))
            )

        reports = {}
        for n in (2, 3, 4, 2):
            a, b = conflict(1), conflict(n)
            single = msg(1, a) + msg(2, b) + num(3, 10) + num(4, 2) + msg(5, h[4])
            evidence = dict(
                type="tendermint/DuplicateVoteEvidence",
                value=dict(
                    vote_a=vote(a),
                    vote_b=vote(b),
                    Timestamp=when(h[4]),
                    TotalVotingPower="10",
                    ValidatorPower="2",
                ),
            )
            req = dict(id=1, method="broadcast_evidence", params=[evidence])
            reply = json.loads(rpc(sender, json.dumps(req).encode()))
            assert "result" in reply, reply
            reports[sha256(single).digest()] = msg(1, msg(1, single))
        codes = [p.wait(timeout=15) for p in peers]
        assert codes == [0] * 4, [p.stderr.read() for p in peers]
    logs = [log.read_bytes() for _, log in active]
    assert logs.count(logs[0]) == 4
    rows = list(frames(logs[0]))[1:]
    second = block(rows[1])
    assert dict(fields(second[1]))[14] == next(
        a for a, k in members if nodes[k] == active[-1]
    )
    assert second[3] == b"".join(reports[k] for k in sorted(reports))
    verify_history(init, rows, [committee] * 2, enable)
    print("line" if mesh else "relay", enable, "evidence, votes and ABCI matched Rust")


if __name__ == "__main__":
    for mesh in (True, False):
        for enable in (0, 2):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), mesh, enable)
