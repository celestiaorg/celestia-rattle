"""Observe proposal and prevote delivery while a Rust transport peer holds the round open."""

from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from select import select
from subprocess import PIPE, Popen
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from broadcast_commit import rpc
from follow_peer import node
from participants import setup
from protocol import fields, frames, msg, num
from live_votes import verify_history


def run(path, enable, pause_offer=False, spoke=False):
    nodes, init, _, _ = setup(path, 4, enable)
    keys = sorted(nodes, key=lambda k: sha256(k).digest()[:20])
    chain = dict(fields(next(fields(init))[1]))[2]
    with ExitStack() as stack:
        procs = []
        clients = []
        order = keys[:3]
        if spoke:
            order[0], order[1] = order[1], order[0]
        for i, k in enumerate(order):
            home, log = nodes[k]
            link = "--round-port=0" if not i else f"--round-peer={relay}"
            proc, http = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={home}",
                    link,
                    "--round-timeout-ms=12000",
                    "--stop-height=1",
                    "--block-ms=100",
                )
            )
            if not i:
                relay = proc.stderr.readline().decode().strip()
            elif k != keys[0]:
                clients.append(http)
            procs.append(proc)
        delayed = stack.enter_context(
            Popen(
                [
                    "target/peer_oracle",
                    chain,
                    relay,
                    "pause-offer" if pause_offer else "pause-prevote",
                ],
                stdout=PIPE,
                stderr=PIPE,
            )
        )
        stack.callback(delayed.kill)
        assert select([delayed.stdout], [], [], 10)[0]
        expected = b"waiting for proposal" if pause_offer else b"proposal received"
        assert delayed.stdout.readline().strip() == expected, delayed.stderr.read()
        for http in clients:
            end = monotonic() + 4
            while True:
                result = json.loads(rpc(http, None, "/dump_consensus_state"))["result"]
                view = result["peers"][0]["peer_state"]
                if pause_offer and int(view["stats"]["block_parts"]) > 0:
                    break
                if not pause_offer and int(view["stats"]["votes"]) == 2:
                    assert view["round_state"]["step"] == 4
                    break
                assert monotonic() < end, view
                sleep(0.03)
        assert delayed.poll() is None
        assert all(len(list(frames(nodes[k][1].read_bytes()))) == 1 for k in keys[:3])
        delayed.terminate()
        for proc in procs:
            assert proc.wait(timeout=15) == 0, proc.stderr.read()
    logs = [nodes[k][1].read_bytes() for k in keys[:3]]
    assert logs.count(logs[0]) == 3
    vals = [
        msg(1, sha256(k).digest()[:20]) + msg(2, msg(1, k)) + num(3, 2) for k in keys
    ]
    committee = b"".join(msg(1, v) for v in vals) + msg(2, vals[0])
    rows = list(frames(logs[0]))[1:]
    verify_history(init, rows, [committee], enable)
    print(
        "Early delivery matched Rust",
        "proposal" if pause_offer else "votes",
        "spoke proposer" if spoke else "relay proposer",
        "extensions",
        enable,
    )


if __name__ == "__main__":
    for enable in (0, 1):
        for pause_offer, spoke in [(False, False), (True, False), (True, True)]:
            with TemporaryDirectory() as tmp:
                run(Path(tmp), enable, pause_offer, spoke)
