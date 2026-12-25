"""Restart a validator group with one signer ahead after a precommit timeout."""

import json
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from apply_chain import encode
from live_votes import verify_history
from broadcast_commit import rpc
from follow_peer import node
from observer_stream import receive, exchange
from participants import setup
from mesh_roster import roster
from protocol import fields, frame, frames, msg, num


def run(
    path,
    leader,
    locked=False,
    enable=1,
    shared=False,
    transition=None,
    divided=False,
    ring=False,
):
    keys, init, time, _ = setup(path, 4, enable)
    order = sorted(keys, key=lambda key: sha256(key).digest()[:20])
    time[1] += 1
    with ExitStack() as stack:
        group = []
        urls = []
        for k in order:
            home, log = keys[k]
            proc, url = stack.enter_context(node(log, init, f"--validator={home}"))
            urls.append(url)
            receive(proc)
            group.append(proc)

        def step(i, stage, votes=(), r=0, proposal=None, proof=(), error=False):
            q = num(1, 1) + num(2, stage) + msg(3, encode(time)) + num(7, r)
            q += b"".join(msg(6, v) for v in votes)
            if proposal:
                q += msg(4, proposal[2]) + msg(5, proposal[1])
            q += b"".join(msg(8, v) for v in proof)
            raw = exchange(group[i], msg(9, q))[0]
            response = dict(fields(raw))
            if stage == 32:
                response[3] = [v for k, v in fields(raw) if k == 3]
            assert (15 in response) == error, response.get(15)
            return response

        def check_valid(i, expected_lock, expected_valid):
            def inspect(addr):
                state = json.loads(rpc(addr, None, "/dump_consensus_state"))["result"][
                    "round_state"
                ]
                short = json.loads(rpc(addr, None, "/consensus_state"))["result"][
                    "round_state"
                ]
                assert state["locked_round"] == expected_lock
                assert state["valid_round"] == expected_valid
                assert state["valid_block"] and short["valid_block_hash"]
                assert bool(short["locked_block_hash"]) == (expected_lock >= 0)
                if transition in ("proposer", "peer", "peer-offline"):
                    previous = next(v for v in state["votes"] if v["round"] == 1)
                    assert previous in short["height_vote_set"]
                    assert all(
                        previous["prevotes"][j] != "nil-Vote"
                        for j in range(4)
                        if j != i
                    )
                return state["valid_block"], short["valid_block_hash"]

            previous = inspect(urls[i])
            group[i].kill()
            group[i].wait(timeout=5)
            home, log = keys[order[i]]
            with node(log, init, f"--validator={home}") as (proc, url):
                receive(proc)
                assert inspect(url) == previous

        committee = step(0, 0)[2]
        if transition in ("valid", "valid-peer"):
            first = step(0, 32)
            prevotes = [step(i, 1, proposal=first)[1] for i in (0, 1, 2)]
            absent = step(3, 4)[1]
            split = prevotes[:2] + [absent]
            commits = [step(i, 5, split)[1] for i in range(4)]
            # All validators precommitted nil before the third block
            # prevote reached the only holder of a valid block.
            holder = 1 if transition == "valid" else 2
            result = step(holder, 5, prevotes)
            assert result[1] == commits[holder] and result[5] == 1
            assert 6 not in step(holder, 0)
        elif transition in ("relock", "lock-majority"):
            # Give one more validator the block prevote quorum each round.
            # The other three see a split and precommit nil. The fourth
            # validator misses every proposal, then goes offline as proposer.
            offer = step(0, 32)
            for r in range(3):
                if r:
                    offer = step(r, 32, r=r, proposal=offer, proof=prevotes)
                prevotes = [
                    step(i, 1, r=r, proposal=offer, proof=offer[3])[1] for i in range(3)
                ]
                absent = step(3, 4, r=r)[1]
                split = prevotes[:2] + [absent]
                step(r, 2, prevotes, r=r, proposal=offer, proof=offer[3])
                commits = [step(i, 5, split, r=r)[1] for i in range(4) if i != r]
                for i in range(4):
                    step(i, 6, commits, r=r)
            assert all(6 in step(i, 0) for i in range(3))
            assert 6 not in step(3, 0)
            if transition == "lock-majority":
                other = step(3, 32, r=3)
                assert other[2] != offer[2]
            elif leader:
                # Restart after the renewal is durable on one signer.
                votes = [step(i, 4, r=3)[1] for i in range(3)]
                step(1, 5, votes[:2], r=3, error=True)
                signed = step(1, 5, votes, r=3)[1]
                assert dict(fields(signed))[4] == dict(fields(offer[1]))[5]
                assert step(1, 5, votes, r=3)[1] == signed
                state = json.loads(rpc(urls[1], None, "/dump_consensus_state"))[
                    "result"
                ]["round_state"]
                assert state["locked_round"] == 3 and state["proposal"] is None
                check_valid(1, 3, 1)
        elif locked:
            # One validator receives all three prevotes before timing out.
            holder = (
                (3 if transition in ("peer", "peer-offline") else 2)
                if transition
                else (2 if shared else 1)
            )
            first = step(0, 32)
            missing = 2 if holder == 3 else 3
            prevotes = [step(i, 1, proposal=first)[1] for i in range(4) if i != missing]
            absent = step(missing, 4)[1]
            split = prevotes[:2] + [absent]
            step(holder, 5, prevotes, error=True)
            signed = step(holder, 2, prevotes, proposal=first)[1]
            assert dict(fields(signed))[4] == dict(fields(first[1]))[5]
            step(holder, 5, split, error=True)
            if divided:
                # Two signers saw the prevote majority. The other two timed
                # out with split prevotes. No block or nil decision exists.
                second = 2 if holder == 1 else 1
                commits = [signed, step(second, 2, prevotes, proposal=first)[1]]
                commits += [step(i, 5, split)[1] for i in (0, 3)]
                step(holder, 6, commits[:2] + [signed], error=True)
                step(holder, 6, commits[:2] + [absent], error=True)
                step(holder, 3, commits, proposal=first, error=True)
            else:
                commits = [step(i, 5, split)[1] for i in range(4) if i != holder]
            step(0, 2, prevotes, proposal=first, error=True)
            step(holder, 6, commits[:2], error=True)
        else:
            prevotes = [step(i, 4)[1] for i in range(4)]
            commits = [step(i, 5, prevotes)[1] for i in range(4)]
        final_round = 2 if transition else 1
        if transition in ("valid", "valid-peer"):
            final_round = 1
            step(holder, 6, commits)
            status = step(holder, 0)
            check_valid(holder, -1, 0)
            assert 6 not in status and dict(fields(status[7]))[1] == first[2]
            if holder != 1:
                assert 7 not in step(1, 0)
            # Reconnect before requesting the proposal. The proposer must
            # recover the certificate even though nobody is locked.
            offer = first
        elif transition in ("relock", "lock-majority"):
            final_round = 3
            if transition == "relock":
                order.pop()
        elif transition == "lock-minority":
            for i in range(4):
                step(i, 6, commits)
            offer = step(1, 32, r=1)
            assert offer[2] != first[2]
            final_round = 1
        elif transition == "gap":
            # Three signers advance while the fourth still has its local
            # precommit and prevote certificate from round zero.
            final_round = 3
            peers = [i for i in range(4) if i != holder]
            for r in range(final_round):
                for i in peers:
                    step(i, 6, commits, r=r)
                if r + 1 < final_round:
                    votes = [step(i, 4, r=r + 1)[1] for i in peers]
                    commits = [step(i, 5, votes, r=r + 1)[1] for i in peers]
            step(holder, 6, commits, r=1, error=True)
            step(holder, 6, commits[:2], r=2, error=True)
            step(holder, 6, commits + [commits[0]], r=2, error=True)
            step(holder, 6, votes, r=2, error=True)
            assert 4 not in step(holder, 0)
            offer = first
        elif transition == "late":
            for i in range(4):
                step(i, 6, commits)
            # Holder prevotes its lock. Only then does the new proposal
            # arrive with three current-round prevotes from the peers.
            second = step(1, 32, r=1)
            assert second[2] != first[2]
            carried = step(holder, 4, r=1)[1]
            votes = [step(i, 1, r=1, proposal=second)[1] for i in (0, 1, 3)]
            split = votes[:2] + [carried]
            step(holder, 2, split, r=1, proposal=second, error=True)
            step(holder, 2, votes, r=1, proposal=first, error=True)
            assert step(holder, 4, r=1)[1] == carried
            signed = step(holder, 2, votes, r=1, proposal=second)[1]
            assert dict(fields(signed))[4] == dict(fields(second[1]))[5]
            assert step(holder, 2, votes, r=1, proposal=second)[1] == signed
            commits = [step(i, 5, split, r=1)[1] for i in (0, 1, 3)]
            for i in range(4):
                step(i, 6, commits, r=1)
            offer = step(holder, 32, r=2)
            assert offer[2] == second[2] and offer[3] == votes
            check_valid(holder, 1, 1)
        elif transition:
            for i in range(4):
                step(i, 6, commits)
            peers = [i for i in range(4) if i != holder]
            if transition == "nil":
                votes = [step(i, 4, r=1)[1] for i in peers]
            else:
                second = step(1, 32, r=1)
                assert second[2] != first[2]
                step(holder, 1, r=1, proposal=second, error=True)
                votes = [step(i, 1, r=1, proposal=second)[1] for i in peers]
            carried = step(holder, 4, r=1)[1]
            assert dict(fields(carried))[4] == dict(fields(first[1]))[5]
            assert step(holder, 4, r=1)[1] == carried
            step(holder, 5, votes[:2], r=1, error=True)
            if transition == "nil":
                if enable:
                    late = step(holder, 5, votes[:2] + [carried], r=1)[1]
                    assert 6 in step(holder, 0)
                commits = [step(i, 5, votes, r=1)[1] for i in range(4)]
                if enable:
                    assert commits[holder] == late
                assert 6 not in step(holder, 0)
            else:
                step(0, 2, votes, r=1, proposal=second)
                split = votes[:2] + [carried]
                commits = [step(i, 5, split, r=1)[1] for i in (1, 2, 3)]
                assert 6 in step(holder, 0)
            for i in range(4):
                step(i, 6, commits, r=1)
            if transition == "nil":
                offer = step(2, 32, r=2)
                assert offer[2] == first[2] and offer[3] == prevotes
            else:
                assert 6 in step(holder, 0)
                if holder == 2:
                    for bad in (prevotes, votes[:2], split):
                        step(2, 32, r=2, proposal=second, proof=bad, error=True)
                        assert 6 in step(holder, 0)
                offer = step(2, 32, r=2, proposal=second, proof=votes)
                assert offer[2] == second[2] and offer[3] == votes
                if holder != 2:
                    step(holder, 1, r=2, proposal=offer, proof=split, error=True)
                    assert 6 in step(holder, 0)
                    step(holder, 1, r=2, proposal=offer, proof=votes)
                assert 6 not in step(holder, 0)
            state = json.loads(rpc(urls[holder], None, "/dump_consensus_state"))[
                "result"
            ]["round_state"]
            assert state["locked_round"] == -1
            check_valid(holder, -1, 0)
            if transition == "peer-offline":
                # Only the recipient can retransmit the signed round-two
                # proposal, including its proof from round one.
                order.pop(2)
        else:
            # Only the next proposer persists the transition.
            step(1, 6, commits)
            if locked and not shared:
                state = json.loads(rpc(urls[1], None, "/dump_consensus_state"))[
                    "result"
                ]["round_state"]
                assert (
                    state["round"] == 1
                    and state["locked_round"] == 0
                    and state["proposal"] is None
                )

            if shared:
                for proof in ([], prevotes[:2], split, commits):
                    step(1, 32, r=1, proposal=first, proof=proof, error=True)
                # The proposer must obtain the lock over the network on restart.
                offer = first
            else:
                offer = step(1, 32, r=1)
            if locked and not shared:
                assert offer[2] == first[2] and offer[3] == prevotes
                assert dict(fields(offer[1])).get(4, 0) == 0
                chain = dict(fields(dict(fields(init))[5]))[2]
                request = msg(1, chain) + num(2, 1) + msg(5, committee) + num(7, enable)
                request += b"".join(msg(8, num(1, 2) + msg(5, v)) for v in offer[3])
                request += msg(8, num(1, 1) + num(2, 1)) + msg(9, offer[1])
                check_output(
                    ["target/nodestore_oracle", "--height-votes"], input=frame(request)
                )
                for proof in (
                    [],
                    prevotes[:2],
                    prevotes[:2] + prevotes[:1],
                    split,
                    commits,
                ):
                    step(1, 1, r=1, proposal=offer, proof=proof, error=True)
            assert step(1, 0)[4] == 1 and 4 not in step(0, 0)

    if leader:
        relay_index = holder if transition in ("gap", "lock-minority") else 1
        order[0], order[relay_index] = order[relay_index], order[0]
    if ring:
        # Put the only proof holder opposite the next proposer.
        order[2], order[3] = order[3], order[2]
        endpoints = roster(path / "mesh", [keys[k] for k in order], ring=True)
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
                    *(
                        endpoints[home]
                        if ring
                        else [endpoint, f"--round-size={len(order)}"]
                    ),
                    "--block-ms=150",
                    "--stop-height=2",
                )
            )
            if i == 0:
                relay = proc.stderr.readline().decode().strip()
            peers.append(proc)
        for p in peers:
            assert p.wait(timeout=15) == 0, p.stderr.read()
    logs = [keys[k][1].read_bytes() for k in order]
    assert logs.count(logs[0]) == len(order)
    rows = list(frames(logs[0]))[1:]
    assert len(rows) == 2
    first_decision = dict(fields(dict(fields(rows[0]))[7]))
    assert first_decision[1] == offer[2]
    assert dict(fields(first_decision[2]))[2] == final_round
    if transition in ("lock-minority", "lock-majority"):
        flags = [dict(fields(v))[1] for k, v in fields(first_decision[2]) if k == 4]
        assert flags == ([2, 2, 2, 3] if transition == "lock-majority" else [2] * 4), (
            flags
        )
    verify_history(init, rows, [committee] * 2, enable)
    print(
        "Recovered round",
        final_round,
        transition,
        "from",
        "ring" if ring else "relay" if leader else "spoke",
        "with lock",
        locked,
        "shared",
        shared,
        "extensions",
        enable,
        "split precommits",
        divided,
        "and matched Rust through height two",
    )


if __name__ == "__main__":
    for leader in (False, True):
        with TemporaryDirectory() as tmp:
            run(Path(tmp), leader)
        for enable in (0, 1):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), leader, True, enable)
            with TemporaryDirectory() as tmp:
                run(Path(tmp), leader, True, enable, True)
            with TemporaryDirectory() as tmp:
                run(Path(tmp), leader, True, enable, divided=True)
    for transition in (
        "nil",
        "proposer",
        "peer",
        "peer-offline",
        "late",
        "valid",
        "valid-peer",
    ):
        for enable in (0, 1):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), False, True, enable, transition=transition)
    for leader in (False, True):
        for enable in (0, 1):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), leader, True, enable, transition="gap")
    for leader in (False, True):
        for enable in (0, 1):
            with TemporaryDirectory() as tmp:
                run(Path(tmp), leader, True, enable, transition="relock")

    for transition in ("lock-majority", "lock-minority"):
        for leader in (False, True):
            for enable in (0, 1):
                with TemporaryDirectory() as tmp:
                    run(Path(tmp), leader, True, enable, transition=transition)
