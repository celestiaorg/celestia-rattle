"""Four live consensus signers using independent applications and logs."""

from contextlib import ExitStack
import json
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

from apply_chain import sign, blobs, sample
from broadcast_commit import rpc
from follow_peer import node
from participants import setup
from mesh_roster import roster
from protocol import frame, frames, fields, num, msg
from live_votes import verify_history


def large_blob(key, addr, chain):
    size = 70000
    tx = sign(
        key,
        addr,
        seq=0,
        chain=chain,
        account=2,
        fee_amount=20000,
        gas=2000000,
        messages=[blobs(addr, size)],
    )
    return msg(1, tx) + msg(2, dict(fields(sample(size)))[2]) + msg(3, b"BLOB")


def check(
    path, enable, missing=False, behind=False, mesh=False, ring=False, line=False
):
    nodes, init, _, tx = setup(path, 4, enable, make_tx=large_blob if enable else None)
    absent = min(nodes, key=lambda k: sha256(k).digest()[:20]) if missing else None
    active = [v for k, v in nodes.items() if k != absent]
    for end in (2, 6, 9) if missing else (2, 6):
        if end == 9:
            # Rejoin from genesis after six decisions, including a signed
            # transaction and two rounds where this signer was absent.
            active.insert(0 if behind else len(active), nodes[absent])
        if mesh:
            endpoints = roster(
                path / "mesh",
                active,
                ring and len(active) == 4,
                line and len(active) == 4,
            )
        with ExitStack() as stack:
            peers = []
            for i, (home, log) in enumerate(active):
                options = [
                    f"--validator={home}",
                    "--block-ms=250",
                    f"--stop-height={end}",
                ]
                if mesh:
                    options.extend(endpoints[home])
                    options.append("--cat-port=0" if i == 0 else f"--cat-peer={cat}")
                elif missing:
                    options.append(f"--round-size={len(active)}")
                if not mesh and i == 0:
                    options.extend(["--cat-port=0", "--round-port=0"])
                elif not mesh:
                    options.extend([f"--round-peer={relay}", f"--cat-peer={cat}"])
                proc, http = stack.enter_context(node(log, init, *options))
                peers.append(proc)
                if i == 0:
                    cat = proc.stderr.readline().decode().strip()
                    relay = proc.stderr.readline().decode().strip()
                    assert "@127.0.0.1:" in relay, relay
                    if end == 6:
                        body = dict(
                            id=1,
                            method="broadcast_tx_sync",
                            params=[b64encode(tx).decode()],
                        )
                        reply = json.loads(rpc(http, json.dumps(body).encode()))
                        assert reply["result"]["code"] == 0, reply
            for _ in range(450):
                if all(p.poll() is not None for p in peers):
                    break
                if any(p.poll() not in (0, None) for p in peers):
                    break
                sleep(0.05)
            assert all(p.poll() == 0 for p in peers), [
                (p.poll(), p.stderr.read() if p.poll() is not None else b"running")
                for p in peers
            ]
        logs = [log.read_bytes() for _, log in active]
        assert logs.count(logs[0]) == len(active)
        assert len(list(frames(logs[0]))) == end + 1
    members = sorted((sha256(k).digest()[:20], k) for k in nodes)
    vals = [msg(1, a) + msg(2, msg(1, p)) + num(3, 2) for a, p in members]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
    rows = list(frames(logs[0]))[1:]
    elected = set()
    txs = []
    rounds = []
    for h, raw in enumerate(rows, 1):
        d = dict(fields(dict(fields(raw))[7]))
        assert (3 in d) == bool(enable and h >= enable)
        rounds.append(dict(fields(d[2])).get(2, 0))
        signatures = [dict(fields(v)) for tag, v in fields(d[2]) if tag == 4]
        assert len(signatures) == 4
        assert sum(item[1] == 1 for item in signatures) == int(missing and h <= 6)
        block = dict(fields(d[1]))
        txs.extend(v for k, v in fields(block[2]) if k == 1)
        elected.add(dict(fields(block[1]))[14])
    assert rounds == ([1, 0, 0, 0, 1, 0, 0, 0, 0] if missing else [0] * 6), rounds
    assert len(elected) == len(active) and txs == [tx], (len(elected), len(txs))
    verify_history(init, rows, [committee] * len(rows), enable)
    print(
        enable,
        "line" if line else "ring" if ring else "mesh" if mesh else "relay",
        "relay rejoined"
        if behind
        else ("one validator rejoined" if missing else "all validators online"),
        "rounds",
        rounds,
        "RPC transaction and restart matched Rust",
    )


def minority(path, absent):
    nodes, init, _, _ = setup(path, 4, 2)
    ordered = sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    active = [nodes[k] for k in ordered[int(absent) : int(absent) + 2]]
    with ExitStack() as stack:
        peers = []
        for i, (home, log) in enumerate(active):
            endpoint = "--round-port=0" if not i else f"--round-peer={relay}"
            proc, _ = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    "--round-size=2",
                    "--stop-height=1",
                    "--block-ms=100",
                    endpoint,
                )
            )
            if not i:
                relay = proc.stderr.readline().decode().strip()
            peers.append(proc)
        for p in peers:
            assert p.wait(timeout=12) == 2
            assert b"missing block majority" in p.stderr.read()
        assert all(log.read_bytes() == frame(init) for _, log in active)
    print(
        "Two of four validators lacked voting power, no commit, absent proposer", absent
    )


if __name__ == "__main__":
    for absent in (False, True):
        with TemporaryDirectory() as tmp:
            minority(Path(tmp), absent)
    for enable in [0, 2]:
        with TemporaryDirectory() as tmp:
            check(Path(tmp), enable)
        with TemporaryDirectory() as tmp:
            check(Path(tmp), enable, True)
        with TemporaryDirectory() as tmp:
            check(Path(tmp), enable, True, behind=True)
