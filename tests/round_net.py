"""Four live consensus signers using independent applications and logs."""

from contextlib import ExitStack
import json
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from time import sleep

from apply_chain import sign, blobs, sample
from broadcast_commit import rpc
from follow_peer import node
from participants import setup
from protocol import frame, frames, fields, num, msg, oracle
from commit_vectors import exe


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


def check(path, enable):
    nodes, init, _, tx = setup(path, 4, enable, make_tx=large_blob if enable else None)
    for end in (2, 6):
        with ExitStack() as stack:
            peers = []
            for i, (home, log) in enumerate(nodes.values()):
                options = [
                    f"--validator={home}",
                    "--block-ms=250",
                    f"--stop-height={end}",
                ]
                if i == 0:
                    options.extend(["--cat-port=0", "--round-port=0"])
                else:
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
        logs = [log.read_bytes() for _, log in nodes.values()]
        assert logs.count(logs[0]) == 4
        assert len(list(frames(logs[0]))) == end + 1
    members = sorted((sha256(k).digest()[:20], k) for k in nodes)
    vals = [msg(1, a) + msg(2, msg(1, p)) + num(3, 2) for a, p in members]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
    records = []
    elected = set()
    txs = []
    for h, raw in enumerate(list(frames(logs[0]))[1:], 1):
        d = dict(fields(dict(fields(raw))[7]))
        assert (3 in d) == bool(enable and h >= enable)
        block = dict(fields(d[1]))
        txs.extend(v for k, v in fields(block[2]) if k == 1)
        elected.add(dict(fields(block[1]))[14])
        records.append(frame(msg(1, d[1]) + msg(2, committee) + msg(3, d[2])))
    assert len(elected) == 4 and txs == [tx], (len(elected), len(txs))
    calls = frames(check_output(["target/nodestore_oracle"], input=b"".join(records)))
    answers = oracle(
        frame(init)
        + b"".join(frame(p) + frame(f) + frame(msg(11)) for p, f in zip(calls, calls))
    )
    assert list(frames(check_output([exe, "observe-chain"], input=logs[0]))) == [
        r for _, r, _ in answers
    ]
    print(
        enable,
        "four independent validators, six commits, four proposers, one RPC transaction and restart matched Rust",
    )


if __name__ == "__main__":
    for enable in [0, 2]:
        with TemporaryDirectory() as tmp:
            check(Path(tmp), enable)
