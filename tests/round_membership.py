"""Change the live committee using staking transactions and check Rust ABCI."""

import json
from base64 import b64encode
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from apply_chain import address, ec, encode, sign
from broadcast_commit import rpc
from commit_vectors import exe
from follow_peer import node, wait
from live_votes import verify_commits
from participants import setup
from protocol import fields, frame, frames, msg, num, oracle
from signed_registration import register
from signed_rewards import operator
from undelegate_gas import unbond


def run(path, enable, adding, remove_relay=False):
    def transaction(key, sender, chain):
        nonlocal new_key, new_addr
        if adding:
            new_key = check_output([exe, "validator-init", path / "new", chain])
            key = ec.generate_private_key(ec.SECP256K1())
            sender = new_addr = address(key)
            action = register(sender, new_key, amount=b"1000000")
        else:
            action = unbond(sender, operator(sender), 2000000)
        return sign(
            key,
            sender,
            seq=0,
            chain=chain,
            account=2,
            fee_amount=12000,
            gas=1000000,
            messages=[action],
        )

    new_key = new_addr = None
    nodes, init, _, tx = setup(path, 4, enable, make_tx=transaction)
    if adding:
        obj = dict(fields(next(fields(init))[1]))
        app = json.loads(obj[5])
        app["auth"]["accounts"][-1]["address"] = new_addr.decode()
        app["bank"]["balances"][-2]["address"] = new_addr.decode()
        obj[5] = json.dumps(app).encode()
        init = msg(5, encode(obj))
    departing = next(iter(nodes))
    keys = sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    relay_key = (
        departing if remove_relay else next(k for k in keys[1:] if k != departing)
    )
    order = [relay_key] + [k for k in keys if k != relay_key]
    if adding:
        nodes[new_key] = (path / "new", path / "new-log")
        order.append(new_key)
    with ExitStack() as stack:
        relay = http = None
        processes = []
        for k in order:
            home, log = nodes[k]
            if k == new_key:
                wait(http, 6)
            endpoint = "--round-port=0" if not processes else f"--round-peer={relay}"
            proc, addr = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    "--block-ms=250",
                    "--stop-height=10",
                    endpoint,
                )
            )
            if not processes:
                http = addr
                relay = proc.stderr.readline().decode().strip()
            if len(processes) == 3:
                wait(http, 1)
                body = {
                    "id": 1,
                    "method": "broadcast_tx_sync",
                    "params": [b64encode(tx).decode()],
                }
                reply = json.loads(rpc(http, json.dumps(body).encode()))
                assert reply["result"]["code"] == 0, reply
            processes.append(proc)
        for proc in processes:
            assert proc.wait(timeout=25) == 0, proc.stderr.read()
    rows = list(frames(nodes[relay_key][1].read_bytes()))
    assert len(rows) == 11
    active = None
    records = []
    committees = []
    for h, raw in enumerate(rows[1:], 1):
        d = dict(fields(dict(fields(raw))[7]))
        block = dict(fields(d[1]))
        if tx in [v for k, v in fields(block[2]) if k == 1]:
            assert active is None
            active = h + 2
        members = [(k, 2) for k in keys]
        if active and h >= active:
            if adding:
                members.append((new_key, 1))
            else:
                members.remove((departing, 2))
        vals = [
            msg(1, sha256(k).digest()[:20]) + msg(2, msg(1, k)) + num(3, p)
            for k, p in members
        ]
        committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
        committees.append(committee)
        signatures = [dict(fields(v))[1] for k, v in fields(d[2]) if k == 4]
        assert len(signatures) == len(members), (h, signatures, active)
        if h == 10:
            assert signatures == [2] * len(members)
        records.append(frame(msg(1, d[1]) + msg(2, committee) + msg(3, d[2])))
    assert active and active <= 7, active
    if not adding:
        state = dict(fields((nodes[departing][0] / "state").read_bytes()))
        last = dict(fields(state[3]))
        assert last[1] == 2 and last[2] == active - 1
    for k, (_, log) in nodes.items():
        end = (
            active if not adding and not remove_relay and k == departing else len(rows)
        )
        assert log.read_bytes() == b"".join(map(frame, rows[:end]))
    verify_commits(rows[1:], committees, enable)
    calls = frames(check_output(["target/nodestore_oracle"], input=b"".join(records)))
    expected = oracle(
        frame(init)
        + b"".join(frame(p) + frame(f) + frame(msg(11)) for p, f in zip(calls, calls))
    )
    result = check_output([exe, "observe-chain"], input=b"".join(map(frame, rows)))
    assert list(frames(result)) == [r for _, r, _ in expected]
    print(
        "Added" if adding else "Retired relay" if remove_relay else "Removed",
        "validator at",
        active,
        "extensions",
        enable,
        "matched Rust",
    )


if __name__ == "__main__":
    for enable in (0, 2):
        with TemporaryDirectory() as tmp:
            run(Path(tmp), enable, False, remove_relay=True)
    for adding in (False, True):
        for enable in (0, 2):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), enable, adding)
