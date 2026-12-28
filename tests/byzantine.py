"""Attack honest nodes with a validator that holds a quarter of the power.

Two Go validators and one Rattle validator run against a Byzantine one. Each
attack takes one proposal or vote. The honest validators must vote alike, the
chain must go on, and all nodes must describe the same blocks. Go decides which
blocks are valid.

Usage: bash tests/unit.sh none; CELESTIA_APPD=... python3 tests/byzantine.py [PART...]
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from json import loads
from os import environ
from pathlib import Path
from signal import SIGCONT, SIGSTOP
from shutil import copy, copytree
from sys import argv
from tempfile import TemporaryDirectory
from threading import Event
from urllib.error import HTTPError
import subprocess

from go_node import go_node, ports, run, wait
from p2p_sync import Rattle, send
from start_node import start
from start_validator import OPEN, address, adopt, equal, network

ATTACKER = "target/unit/tests"

# Encodings that Go accepts, although it never writes them.
STRANGE = """unknown-block unknown-header unknown-deep split-header long-numbers defaults
    reordered no-evidence override large round""".split()
INVALID = """time-later time-earlier time-far app-hash app-hash-long results validators
    next-validators consensus-hash data-hash evidence-hash commit-hash proposer
    proposer-short chain height height-negative height-zero parent app-version
    block-version commit-signature commit-absent commit-short commit-long commit-round
    commit-height commit-address commit-flag no-commit garbage empty-block""".split()
REFUSED = """root no-root square-size square-zero square-huge tx-garbage tx-empty tx-zeros
    tx-many-bad tx-too-many tx-huge tx-blob tx-twice tx-changed evidence-power
    evidence-twice evidence-empty evidence-large""".split()
COMPACT = """hashes parity-hashes parity-root last last-zero last-large ranges ranges-far
    ranges-unknown short total total-huge nil pol time unsigned-proposal unsigned two
    both-even both-odd both-even both-odd""".split()
VOTES = """time-future time-end time-past time-zero nil unknown-block same-hash height rounds
    index index-large address bad-signature""".split()
PACKETS = """parts-wrong parts-far parts-large parts-proof haves wants steps noise
    evidence""".split()


@contextmanager
def attacker(home, *args):
    """Yield a Byzantine validator. It attacks when `orders` gets lines."""
    orders = home / "orders"
    orders.touch()
    env = {**environ, "BYZ_ORDERS": str(orders),
           "BYZ_KEYS": "\n".join(f"{home.parent}/v{i}/signer" for i in range(4)),
           "BYZ_ARGS": "\n".join([f"--home={home}", *args])}
    with (home / "node.log").open("ab") as log:
        proc = subprocess.Popen(
            [ATTACKER, "--exact", "byzantine::byzantine_node", "--ignored", "--nocapture"],
            stdout=subprocess.DEVNULL, stderr=log, env=env)
        node = Rattle(proc, None)
        node.text = lambda: (home / "node.log").read_text()

        def ready():
            assert proc.poll() is None, node.text()[-3000:]
            found = [s for s in node.text().splitlines() if s.startswith("rpc ")]
            node.address = found[-1].split()[1] if found else None
            return found

        def order(kind, names):
            """Run attacks one after the other, and wait until the last began."""
            done = len(node.rows(kind))
            with orders.open("a") as f:
                f.writelines(f"{kind} {name}\n" for name in names)
            end = done + len(names)
            for count in range(done, end):
                wait(f"{kind} {names[count - done]}", lambda: ready()
                     and len(node.rows(kind)) > count, 180)

        def rows(kind):
            lines = [s.split() for s in node.text().splitlines() if s.startswith(f"byz {kind} ")]
            return [row[2:] for row in lines]

        node.ready, node.order, node.rows = ready, order, rows
        try:
            yield node
        finally:
            proc.kill()
            proc.wait()


class Net:
    """Validators 0 and 1 are Go, 2 is Rattle and 3 attacks."""

    def __init__(self, tmp, stack):
        self.tmp, self.homes = tmp, network(tmp, 4)
        self.ports = ports(4)
        for home in self.homes:
            adopt(home)
        ids = [run(h, "comet", "show-node-id") for h in self.homes]
        self.book = [f"{i}@127.0.0.1:{p}" for i, p in zip(ids, self.ports)]
        self.goes = [stack.enter_context(go_node(self.homes[i], dict(
            laddr=f"tcp://127.0.0.1:{self.ports[i]}", persistent_peers=self.others(i),
            pex=False), height=0)) for i in range(2)]
        self.context = start(self.homes[2], *self.options(2))
        self.ours = self.context.__enter__()
        stack.callback(self.stop)
        self.enemy = stack.enter_context(attacker(self.homes[3], *self.options(3)))
        for node in (self.ours, self.enemy):
            wait("first block", node.ready, 90)
        set_ = wait("validators", lambda: self.goes[0].rpc("validators"))["validators"]
        self.order = [v["address"] for v in set_]
        self.index = [self.order.index(address(h)) for h in self.homes]

    def others(self, i):
        return ",".join(a for j, a in enumerate(self.book) if j != i)

    def options(self, i):
        return [*OPEN, f"--validator={self.homes[i]}/signer",
                f"--p2p-laddr=127.0.0.1:{self.ports[i]}", f"--persistent-peers={self.others(i)}"]

    def stop(self):
        self.context.__exit__(None, None, None)

    def restart(self):
        self.stop()
        self.context = start(self.homes[2], *self.options(2))
        self.ours = self.context.__enter__()
        wait("restart", self.ours.ready, 90)

    def progress(self, count=2):
        height = self.goes[0].height() + count
        for node in (*self.goes, self.ours, self.enemy):
            assert node.ready() if hasattr(node, "ready") else True
            wait("progress", lambda: node.height() >= height, 120)
        return height

    def prevotes(self, height, block):
        """How the honest validators voted on a block of the attacker."""
        rows = {}
        for h, r, kind, *votes in self.enemy.rows("seen"):
            if int(h) == height and kind == "1":
                rows[int(r)] = [v.split(".")[0] for v in votes]
        [row] = [v for v in rows.values() if v[self.index[3]] == block]
        return [row[self.index[i]] for i in range(3)]


def ask(node, path):
    try:
        return node.rpc(path)
    except HTTPError as error:
        return error.code


def describe(net, heights):
    """All clients get the same answers about these heights."""
    for h in heights:
        for path in ("block", "commit", "header", "validators"):
            path = f"{path}?height={h}"
            wait("block", lambda: net.ours.height() >= h)
            theirs, ours = ask(net.goes[0], path), ask(net.ours, path)
            assert theirs == ours, (path, theirs, ours)
        path = f"blockchain?minHeight={h}&maxHeight={h}"
        theirs, ours = (n.rpc(path)["block_metas"] for n in (net.goes[0], net.ours))
        assert theirs == ours, (path, theirs, ours)


def propose(net, attacks, valid, tries=3):
    first = len(net.enemy.rows("propose"))
    net.enemy.order("propose", attacks)
    net.progress()
    wrong, heights, unseen = [], [], []
    for attack, height, block, honest in net.enemy.rows("propose")[first:]:
        height = int(height)
        votes = net.prevotes(height, honest if block == "none" else block)
        good = block if valid else "nil"
        same = net.goes[0].rpc(f"block?height={height}")["block_id"]["hash"] == block
        print(attack, height, ["yes" if v == block else v[:8] for v in votes], same, flush=True)
        if {*votes} - {"-", good} or same != valid:
            wrong.append((attack, height, votes))
        # Three validators end a height without the fourth, so the attacker does
        # not always see every vote. It then tries again.
        elif votes[2] == "-" or votes[:2] == ["-", "-"]:
            unseen.append(attack)
        else:
            heights.append(height)
    assert not wrong, wrong
    if unseen:
        assert tries > 1, f"votes never seen: {unseen}"
        heights += propose(net, unseen, valid, tries - 1)
    return heights


def newcomer(net, peer):
    """A full node that gets all blocks from one validator."""
    home = net.tmp / f"new{peer}"
    (home / "config").mkdir(parents=True)
    copy(net.homes[0] / "config/genesis.json", home / "config")
    height = net.goes[0].height()
    with start(home, *OPEN, "--p2p-laddr=127.0.0.1:0",
               f"--persistent-peers={net.book[peer]}") as node:
        wait("RPC of a newcomer", node.ready)
        wait("sync", lambda: node.height() >= height, 90)
        equal([net.goes[0], node], 1, height)


def lagging(net):
    """Followers sleep while a block with an unusual encoding is made. Each then
    gets its parts from one peer: a Go node from Rattle, and the reverse."""
    genesis = net.homes[0] / "config/genesis.json"
    home = net.tmp / "lagging"
    (home / "config").mkdir(parents=True)
    copy(genesis, home / "config")
    options = dict(persistent_peers=net.book[2], pex=False)
    with (go_node(net.tmp / "lagging-go", options, genesis=genesis) as go,
          start(home, *OPEN, "--p2p-laddr=127.0.0.1:0",
                f"--persistent-peers={net.book[0]}") as ours):
        wait("consensus", lambda: ours.ready() and "consensus at" in ours.text(), 90)
        log = net.tmp / "lagging-go/node.log"
        wait("consensus of Go", lambda: "SwitchToConsensus" in log.read_text(), 90)
        for attack in ("reordered", "large"):
            for node in (go, ours):
                node.proc.send_signal(SIGSTOP)
            try:
                [height] = propose(net, [attack], True)
            finally:
                for node in (go, ours):
                    node.proc.send_signal(SIGCONT)
            for node in (go, ours):
                wait("the block", lambda: node.height() > height, 90)
            equal([net.goes[0], go, ours], 1, height)


def strange(net):
    describe(net, propose(net, STRANGE, True))
    net.restart()
    net.progress()
    for peer in (2, 0):
        newcomer(net, peer)


def invalid(net):
    propose(net, INVALID, False)


def refused(net):
    propose(net, REFUSED, False)
    # Many more damaged transactions, without a network.
    net.stop()
    subprocess.run([ATTACKER, "--exact", "byzantine::damaged_proposals_are_refused", "--ignored"],
                   env={**environ, "BYZ_HOME": str(net.homes[2])}, check=True)
    net.restart()


def compact(net):
    for attack in COMPACT:
        net.enemy.order("compact", [attack])
        net.progress()


def votes(net):
    for attack in VOTES:
        for kind in ("prevote", "precommit"):
            before = len(net.enemy.rows("vote"))
            with (net.homes[3] / "orders").open("a") as f:
                f.write(f"{kind} {attack}\n")
            wait(f"{kind} {attack}", lambda: len(net.enemy.rows("vote")) > before, 90)
    describe(net, range(net.progress() - 10, net.progress()))


def packets(net):
    for attack in PACKETS:
        net.enemy.order("packet", [attack])
        net.progress()


def punished(net, honest):
    """Only these validators are left, and all nodes go on."""

    def left():
        rows = net.goes[0].rpc("validators")["validators"]
        return {v["address"] for v in rows} == {address(net.homes[i]) for i in honest}

    wait("tombstones", left, 90)
    height = net.goes[0].height()
    for node in (*net.goes, net.ours):
        wait("progress", lambda: node.height() >= height + 3, 90)
    infos = run(net.homes[0], "query", "slashing", "signing-infos", "--output=json",
                f"--node=tcp://127.0.0.1:{net.goes[0].rpc_port}")
    infos = loads(infos)["info"]
    assert sum(bool(i.get("tombstoned")) for i in infos) == 4 - len(honest), infos


def double(net):
    """The attacker votes twice, and loses its stake on all nodes."""
    net.enemy.order("vote", ["double"])
    punished(net, [0, 1, 2])


def twins(net):
    """The same key signs in two honest nodes, which see different peers."""
    home, source = net.tmp / "twin", net.homes[3]
    (home / "config").mkdir(parents=True)
    copy(source / "config/genesis.json", home / "config")
    copytree(source / "signer", home / "signer")
    peers = ",".join(net.book[i] for i in (1, 2))
    with start(home, *OPEN, f"--validator={home}/signer", "--p2p-laddr=127.0.0.1:0",
               f"--persistent-peers={peers}") as twin:
        wait("twin", lambda: twin.ready() and "consensus at" in twin.text(), 90)
        net.progress(20)
    count = len(net.goes[0].rpc("validators")["validators"])
    print("validators after the twins:", count, flush=True)
    for node in (*net.goes, net.ours):
        height = net.goes[0].height()
        wait("progress", lambda: node.height() >= height + 2, 90)


def lunatic(net):
    """The attacker and a Go validator signed a block with a false state."""
    net.progress(8)
    propose(net, ["lunatic"], True)
    punished(net, [0, 2])


def equivocation(net):
    """All but one validator signed another block of a height."""
    net.progress(8)
    propose(net, ["equivocation"], True)
    punished(net, [0])


@contextmanager
def traffic(node):
    """Send transactions all the time, so that most blocks have some."""
    done = Event()

    def work():
        amount = 1
        while not done.is_set():
            send(node, amount)
            amount += 1

    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(work)
        try:
            yield
        finally:
            done.set()
        future.result()


# The parts that share a network. An attack that costs a validator is the last.
GROUPS = [(lagging, strange, invalid, refused, compact, votes, packets, double), (twins,),
          (lunatic,), (equivocation,)]


def attack(parts):
    with TemporaryDirectory(delete="KEEP" not in environ) as tmp, ExitStack() as stack:
        net = Net(Path(tmp), stack)
        print("network in", tmp, flush=True)
        begin = net.goes[0].height()
        with traffic(net.goes[0]):
            for part in parts:
                part(net)
                print(part.__name__, "done at height", net.goes[0].height(), flush=True)
        last = net.goes[0].height() - 1
        for node in (net.goes[1], net.ours):
            wait("last height", lambda: node.height() > last)
        equal([*net.goes, net.ours], begin, last)
        describe(net, range(begin, last + 1))
    print(f"The honest nodes agreed on {last} blocks", flush=True)


def main():
    names = {p.__name__ for group in GROUPS for p in group}
    chosen = {*argv[1:]} or names
    assert chosen <= names, chosen - names
    for group in GROUPS:
        parts = [p for p in group if p.__name__ in chosen]
        if parts:
            attack(parts)


if __name__ == "__main__":
    main()
