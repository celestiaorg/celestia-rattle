"""Compare the consensus RPC of the start command with the one of Go, and change
the validators of a network of both.

Usage: CELESTIA_APPD=... python3 tests/start_rounds.py [rounds|validators...]
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from json import dumps, loads
from pathlib import Path
from shutil import copy
from sys import argv
from tempfile import TemporaryDirectory
from time import sleep

from go_node import CHAIN, go_node, ports, run, wait
from p2p_sync import send
from start_node import start
from start_validator import KEYRING, OPEN, address, adopt, equal, network, signers


class Mixed:
    """Validators 0 and 1 are Go, the others are Rattle."""

    def __init__(self, tmp, stack):
        self.tmp, self.stack = tmp, stack
        self.homes = network(tmp, 4)
        self.ports = ports(4)
        ids = [run(h, "comet", "show-node-id") for h in self.homes]
        self.book = [f"{i}@127.0.0.1:{p}" for i, p in zip(ids, self.ports)]
        self.nodes = []
        for i, home in enumerate(self.homes):
            others = ",".join(a for a in self.book if a != self.book[i])
            if i < 2:
                node = stack.enter_context(go_node(home, dict(
                    laddr=f"tcp://127.0.0.1:{self.ports[i]}", persistent_peers=others,
                    pex=False), height=0))
            else:
                adopt(home)
                node = stack.enter_context(start(
                    home, *OPEN, f"--validator={home}/signer", f"--persistent-peers={others}",
                    f"--p2p-laddr=127.0.0.1:{self.ports[i]}"))
            self.nodes.append(node)
        for node in self.nodes[2:]:
            wait("first block", node.ready, 90)
        wait("first block", lambda: self.nodes[0].height() >= 2)

    def progress(self, count):
        height = self.nodes[0].height() + count
        for node in self.nodes:
            wait("progress", lambda: node.height() >= height, 120)
        return height


def shape(value):
    """The names and kinds of all fields. Null says nothing about its kind."""
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shape(v) for v in value]
    return type(value).__name__


def merge(a, b, path=""):
    """One shape for all samples of a node."""
    if a in (None, "NoneType"):
        return b
    if b in (None, "NoneType"):
        return a
    if isinstance(a, dict) and isinstance(b, dict):
        assert list(a) == list(b), (path, list(a), list(b))
        return {k: merge(a[k], b[k], f"{path}/{k}") for k in a}
    if isinstance(a, list) and isinstance(b, list):
        whole = None
        for item in a + b:
            whole = merge(whole, item, path + "[]")
        return [] if whole is None else [whole]
    assert a == b, (path, a, b)
    return a


def differences(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict) and list(a) == list(b):
        for k in a:
            yield from differences(a[k], b[k], f"{path}/{k}")
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for x, y in zip(a, b):
            yield from differences(x, y, path + "[]")
    elif a != b:
        yield path, a, b


def sample(node, path, count):
    found = []
    for _ in range(count):
        found.append(node.rpc(path))
        sleep(0.05)
    return found


def stable(state):
    """What two nodes in the same step agree on."""
    state = state["round_state"]
    votes = [len(r["prevotes"]) for r in state["votes"]]
    names = ("validators", "last_validators", "proposal", "proposal_block", "locked_round",
             "locked_block", "valid_round", "valid_block", "commit_round",
             "triggered_timeout_precommit")
    return {"votes": votes, **{n: state[n] for n in names}}


def rounds(net):
    ids = {a.split("@")[0]: a for a in net.book}
    # Few samples of any node have a claimed majority for the last commit, so
    # compare the claims of the nodes that have one.
    claims = None
    for path in ("consensus_state", "dump_consensus_state"):
        shapes = [None] * len(net.nodes)
        # A node can lack a rare value in one series.
        for _ in range(8):
            with ThreadPoolExecutor(4) as pool:
                samples = list(pool.map(lambda n: sample(n, path, 150), net.nodes))
            for i, found in enumerate(samples):
                for item in found:
                    # The peer maps have changing keys.
                    last = item["round_state"].get("last_commit")
                    if last:
                        assert set(last["peer_maj_23s"]) <= set(ids), last["peer_maj_23s"]
                        claims = merge(claims, shape(list(last["peer_maj_23s"].values())))
                        last["peer_maj_23s"] = {}
                    shapes[i] = merge(shapes[i], shape(item))
            for other in shapes[1:]:
                merge(shapes[0], other)
            if all(dumps(other) == dumps(shapes[0]) for other in shapes):
                break
        for other in shapes[1:]:
            assert dumps(other) == dumps(shapes[0]), (
                list(differences(shapes[0], other)))
        print(path, "has the shape of Go", flush=True)

    # The last samples are whole states.
    def place(state):
        state = state["round_state"]
        # Go stays in the prevote step for a delay after two thirds voted for
        # the block, so this step has a part before and a part after that.
        voted = state["step"] == 4 and state["valid_round"]
        return (state["height"], state["round"], state["step"],
                bool(state["proposal"]), bool(state["proposal_block"]), voted)

    def describe(found):
        return {place(s): stable(s) for s in found if s["round_state"]["step"] in (1, 4, 6)}

    theirs, *others = map(describe, samples)
    # Go drops its lock when a height ends, so this must not depend on Rattle.
    for ours in others:
        both = [p for p in theirs if p in ours]
        same = [p for p in both if theirs[p] == ours[p]]
        print(f"{len(same)} of {len(both)} common steps are equal", flush=True)
        for p in both:
            for name in theirs[p]:
                if theirs[p][name] != ours[p][name]:
                    print(p, name, str(theirs[p][name])[:300], str(ours[p][name])[:300])
        assert both and len(same) == len(both)
    for state in (s[-1] for s in samples):
        assert len(state["peers"]) == 3, state["peers"]
        for peer in state["peers"]:
            assert peer["node_address"].split("@")[0] in ids, peer
            assert int(peer["peer_state"]["round_state"]["height"]) > 1, peer
    for path in ("status", "num_unconfirmed_txs", "unconfirmed_txs", "net_info", "health"):
        theirs, ours = net.nodes[0].rpc(path), net.nodes[2].rpc(path)
        for state in (theirs, ours):
            for peer in state.get("peers", []):
                del peer["connection_status"]
        assert merge(shape(theirs), shape(ours)) == merge(shape(ours), shape(theirs)), path
        assert dumps(shape(theirs)) == dumps(shape(ours)), (path, theirs, ours)
        if path == "status":
            for state, i in ((theirs, 0), (ours, 2)):
                assert state["validator_info"]["address"] == address(net.homes[i])
                assert state["validator_info"]["voting_power"] == "5000", state
                assert state["sync_info"]["catching_up"] is False, state


def tx(net, name, *args):
    """Commit a staking transaction of one key and check its result."""
    node = net.nodes[0]
    out = loads(run(net.homes[0], "tx", "staking", *args, KEYRING, "--chain-id", CHAIN,
                    f"--from={name}", "--fees=20000utia", "--gas=300000", "--yes",
                    "--output=json", f"--node=tcp://127.0.0.1:{node.rpc_port}"))
    assert out["code"] == 0, out

    def committed():
        status = node.rpc(f"tx_status?hash=0x{out['txhash']}")
        return status if status["status"] == "COMMITTED" else None

    done = wait("transaction", committed)
    assert done["execution_code"] == 0, done
    return int(done["height"])


def powers(node, height):
    rows = node.rpc(f"validators?height={height}")["validators"]
    return {v["address"]: int(v["voting_power"]) for v in rows}


def expect(net, height, **changes):
    """Validators change two blocks after the transaction, on all nodes."""
    net.progress(4)
    before = powers(net.nodes[0], height + 1)
    after = {**before, **changes}
    after = {k: v for k, v in after.items() if v}
    assert before != after, before
    for node in net.nodes:
        assert powers(node, height + 1) == before
        assert powers(node, height + 2) == after, (powers(node, height + 2), after)
    last = net.nodes[0].height() - 1
    signed = {a for h in range(last - 4, last) for a in signers(net.nodes[0], h)}
    print("signed the last blocks:", len(signed), "of", len(after))
    print("validators at height", height + 2, sorted(after.values()), flush=True)
    return after


def validators(net):
    """Validators join, get and lose power, and leave."""
    first = net.homes[0]
    for kind in ("rattle", "go"):
        i = len(net.homes)
        home = net.tmp / f"v{i}"
        run(home, "init", f"v{i}", "--chain-id", CHAIN)
        copy(first / "config/genesis.json", home / "config")
        others = ",".join(net.book)
        if kind == "go":
            node = net.stack.enter_context(go_node(home, dict(
                persistent_peers=others, pex=False)))
        else:
            adopt(home)
            node = net.stack.enter_context(start(
                home, *OPEN, f"--validator={home}/signer", f"--persistent-peers={others}",
                "--p2p-laddr=127.0.0.1:0"))
            wait("newcomer", node.ready, 90)
        net.homes.append(home)
        net.nodes.append(node)
        net.progress(1)
        run(first, "keys", "add", f"v{i}", KEYRING)
        owner = run(first, "keys", "show", f"v{i}", "-a", KEYRING)
        run(first, "tx", "bank", "send", "validator", owner, "9000000000utia", KEYRING,
                  "--chain-id", CHAIN, "--fees=20000utia", "--yes",
                  f"--node=tcp://127.0.0.1:{net.nodes[0].rpc_port}")
        net.progress(2)
        document = net.tmp / f"v{i}.json"
        document.write_text(dumps({
            "pubkey": loads(run(home, "comet", "show-validator")), "amount": "3000000000utia",
            "moniker": f"v{i}", "commission-rate": "0.2", "commission-max-rate": "1.0",
            "commission-max-change-rate": "1.0", "min-self-delegation": "1"}))
        height = tx(net, f"v{i}", "create-validator", str(document))
        expect(net, height, **{address(home): 3000})
        for _ in range(20):
            last = net.progress(1) - 1
            if address(home) in signers(net.nodes[0], last - 1):
                break
        else:
            raise AssertionError(f"the new {kind} validator does not sign")
        print(f"a {kind} validator joined at height {height + 2}", flush=True)
        operator = run(first, "keys", "show", f"v{i}", "--bech=val", "-a", KEYRING)
        height = tx(net, "validator", "delegate", operator, "1000000000utia")
        expect(net, height, **{address(home): 4000})
    # A Rattle and a Go validator lose power, and a Rattle one leaves.
    for i, amount, power in ((2, 2000, 3000), (1, 1000, 4000), (4, 2000, 2000), (3, 5000, 0)):
        name = "validator" if i == 0 else f"v{i}"
        operator = run(first, "keys", "show", name, "--bech=val", "-a", KEYRING)
        height = tx(net, name, "unbond", operator, f"{amount}000000utia")
        expect(net, height, **{address(net.homes[i]): power})
    # The one that left follows the chain.
    net.progress(3)
    assert address(net.homes[3]) not in powers(net.nodes[3], net.nodes[3].height())


PARTS = dict(rounds=rounds, validators=validators)


def main():
    parts = argv[1:] or list(PARTS)
    with TemporaryDirectory() as tmp, ExitStack() as stack:
        net = Mixed(Path(tmp), stack)
        for name in parts:
            PARTS[name](net)
            print(name, "passed at height", net.progress(2), flush=True)
        equal(net.nodes, 1, net.nodes[0].height() - 1)


if __name__ == "__main__":
    main()
