"""Check local consensus RPC views between individual signed messages."""

from base64 import b64encode
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from apply_chain import encode
from broadcast_commit import rpc
from follow_peer import node
from observer_stream import exchange, receive
from participants import setup
from protocol import fields, frame, msg, num


def check(path, enable):
    keys, init, time, _ = setup(path, 4, enable)
    order = sorted(keys, key=lambda key: sha256(key).digest()[:20])
    time[1] += 1
    with ExitStack() as stack:
        group = []

        def start(k):
            home, log = keys[k]
            proc, addr = stack.enter_context(node(log, init, f"--validator={home}"))
            receive(proc)
            return proc, addr

        group = [start(k) for k in order]

        def view(i, expected):
            def get(name):
                response = json.loads(rpc(group[i][1], None, "/" + name))
                assert "result" in response, response
                return response["result"]["round_state"]

            full = get("dump_consensus_state")
            short = get("consensus_state")
            assert (
                short["height/round/step"]
                == expected
                == f"{full['height']}/{full['round']}/{full['step']}"
            )
            assert full["votes"] == short["height_vote_set"]
            assert (
                full["validators"]["proposer"]["address"]
                == short["proposer"]["address"]
            )
            if full["proposal"]:
                assert (
                    full["proposal"]["block_id"]["hash"] == short["proposal_block_hash"]
                )
            for name in ("locked", "valid"):
                assert short[name + "_block_hash"] == (
                    short["proposal_block_hash"] if full[name + "_block"] else ""
                )
            return full

        def action(i, stage, votes=(), r=0, offer=None, fail=False):
            q = num(1, 1) + num(2, stage) + msg(3, encode(time)) + num(7, r)
            if offer:
                q += msg(4, offer[2]) + msg(5, offer[1])
            q += b"".join(msg(6, v) for v in votes)
            raw = exchange(group[i][0], msg(9, q))[0]
            response = dict(fields(raw))
            assert (15 in response) == fail, response.get(15)
            return raw if stage == 3 else response

        assert view(1, "1/0/1")["last_commit"] is None
        chain = dict(fields(dict(fields(init))[5]))[2]
        committee = action(0, 0)[2]
        request = msg(1, chain) + num(2, 1) + msg(5, committee) + num(7, enable)
        prevotes = [action(i, 4)[1] for i in range(4)]
        before = view(1, "1/0/4")
        action(1, 5, prevotes[:2], fail=True)
        assert before == view(1, "1/0/4")
        commits = [action(i, 5, prevotes)[1] for i in range(4)]
        request += b"".join(msg(8, num(1, 2) + msg(5, v)) for v in prevotes + commits)
        request += msg(8, num(1, 1) + num(2, 1))
        assert view(1, "1/0/6")["locked_round"] == -1
        for i in range(4):
            action(i, 6, commits)
        offer = action(1, 32, r=1)
        proposed = view(1, "1/1/3")
        assert (
            proposed["proposal"]["signature"]
            == b64encode(dict(fields(offer[1]))[7]).decode()
        )
        assert proposed["proposal_block_parts"]["parts_bit_array"] == "x"
        assert proposed["votes"][0]["precommits_bit_array"].startswith("BA{4:xxxx}")
        prevotes = [action(i, 1, (), 1, offer)[1] for i in range(4)]
        assert "PREVOTE(Prevote)" in view(1, "1/1/4")["votes"][1]["prevotes"][1]
        commits = [action(i, 2, prevotes, 1, offer)[1] for i in range(4)]
        locked = view(1, "1/1/6")
        assert locked["locked_round"] == locked["valid_round"] == 1
        assert (
            locked["proposal_block"] == locked["locked_block"] == locked["valid_block"]
        )
        assert locked["votes"][1]["prevotes_bit_array"].startswith("BA{4:xxxx}")
        request += b"".join(msg(8, num(1, 2) + msg(5, v)) for v in prevotes + commits)
        expected = (
            check_output(
                ["target/nodestore_oracle", "--vote-strings"], input=frame(request)
            )
            .decode()
            .splitlines()
        )
        first = locked["votes"][0]
        for j in (1, 2):
            group[j][0].kill()
            group[j][0].wait(timeout=5)
            group[j] = start(order[j])
            restored = view(j, "1/1/6")
            assert restored["proposal"] == locked["proposal"]
            assert restored["locked_block"] == locked["locked_block"]
            assert restored["votes"][1]["prevotes"] == locked["votes"][1]["prevotes"]
        # The checkpoint retains the previous nil precommits only.
        # Compare the complete pre-restart round and post-restart quorum.

        decision = action(1, 3, commits, 1, offer)
        final = view(1, "1/1/8")
        assert final["commit_round"] == 1
        actual = []
        for row in (first, final["votes"][1]):
            for key in ("prevotes", "precommits"):
                actual.append(row[key + "_bit_array"])
                actual.extend(row[key])
        assert actual == expected, [(x, y) for x, y in zip(actual, expected) if x != y]
        exchange(group[1][0], msg(7, decision), 3)
        after = view(1, "2/0/1")
        assert after["proposal"] is None and after["locked_round"] == -1
        assert after["last_commit"]["votes"] == final["votes"][1]["precommits"]
        print("Verified nil, rotation, proposal, lock, restart and commit RPCs", enable)


if __name__ == "__main__":
    for enabled in (0, 1):
        with TemporaryDirectory() as tmp:
            check(Path(tmp), enabled)
