"""Go and Rattle validators with full blocks of blobs, at Mainnet's parameters.

Usage: CELESTIA_APPD=... python3 tests/full_blocks.py [SQUARE [BLOCKS [LOAD...]]]

A load is `small`, `full`, `wide` or `large`. `restart` is a full load during
which the last node is down for some blocks. Every block must commit in round 0.
NODES chooses the validators: g runs Go and r runs Rattle. POOL is how many MB of
transactions wait at each node. LATE is how many blocks may need another round.
"""

from contextlib import ExitStack
from json import dumps, loads
from os import environ
from pathlib import Path
from re import search
from sys import argv
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep

from blob_load import Account, fund, submit
from go_node import CHAIN, go_node, ports, run, wait
from start_node import start
from start_validator import OPEN, address, adopt, equal, network

# The sizes of blobs, how many transfers come with each of them, and how many
# bytes of transactions may wait.
LOADS = {
    "small": (2_000, 3),
    "full": (165_000, 0),
    # 200 of them only fit into a square with 512 shares on each side.
    "wide": (166_000, 0),
    "large": (8_380_000, 0),
}
ACCOUNTS = 400
POOL = int(environ.get("POOL", 96)) << 20


class Load:
    """Keeps the mempools of all nodes filled."""

    def __init__(self, nodes, accounts, kind, limit):
        self.nodes, self.kind, self.limit = nodes, kind, limit
        self.accounts, self.stop = accounts, Event()
        self.sent, self.errors = 0, []
        self.threads = [Thread(target=self.run, args=(i,)) for i in range(4)]

    def run(self, index):
        size, transfers = LOADS[self.kind]
        mine = self.accounts[index::4]
        node = self.nodes[index % len(self.nodes)]
        while not self.stop.is_set():
            for account in mine:
                for tx in [account.transfer] * transfers + [lambda: account.blobs(size)]:
                    while not self.stop.is_set():
                        before = account.sequence
                        try:
                            reply = submit(node.place, tx())
                        except OSError as e:
                            reply = {"error": str(e)}
                        if reply.get("result", {}).get("code", 1) == 0:
                            self.sent += 1
                            break
                        account.sequence = before
                        # A node that restarts forgets its mempool.
                        if found := search(r"sequence mismatch, expected (\d+)", str(reply)):
                            account.sequence = int(found[1])
                        self.errors.append(str(reply)[:300])
                        sleep(0.5)
                if self.stop.is_set():
                    return
                while self.waiting(node) > POOL and not self.stop.is_set():
                    sleep(0.2)

    def waiting(self, node):
        return int(node.rpc("num_unconfirmed_txs")["total_bytes"])

    def __enter__(self):
        for thread in self.threads:
            thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        for thread in self.threads:
            thread.join()


def peak(node):
    """The most memory that a node had, in MB."""
    status = Path(f"/proc/{node.proc.pid}/status").read_text()
    return int(search(r"VmHWM:\s+(\d+)", status)[1]) >> 10


def summary(node, height):
    block = node.rpc(f"block?height={height}")["block"]
    txs = block["data"]["txs"] or []
    size = sum(len(t) for t in txs) * 3 // 4
    return dict(height=height, txs=len(txs), size=size, square=block["data"]["square_size"],
                proposer=block["header"]["proposer_address"],
                time=block["header"]["time"], round=block["last_commit"]["round"])


def restart(stack, nodes, args, blocks):
    """Kill the last node, which runs Rattle, and start it again after some blocks."""
    begin = nodes[0].height()
    wait("full blocks", lambda: nodes[0].height() > begin + 2, 120)
    nodes[-1].proc.kill()
    begin = nodes[0].height()
    wait("missed blocks", lambda: nodes[0].height() > begin + blocks, 60 * blocks)
    node = stack.enter_context(start(*args))
    wait("restart", node.ready, 90)
    node.place, begun = node.address, monotonic()
    missed = nodes[0].height() - node.height()
    wait("catch-up", lambda: node.height() >= nodes[0].height(), 600)
    print(f"caught up with {missed} blocks in {monotonic() - begun:.0f} s")
    return node


def main():
    square = int(argv[1]) if len(argv) > 1 else 256
    blocks = int(argv[2]) if len(argv) > 2 else 8
    loads_ = argv[3:] or ["small", "wide" if square > 256 else "full", "large"]
    kinds = environ.get("NODES", "ggrr")
    with TemporaryDirectory() as tmp:
        tmp = Path(environ.get("KEEP") or tmp)
        homes = network(tmp, len(kinds))
        genesis = loads((homes[0] / "config/genesis.json").read_text())
        accounts = [Account(b"load %d" % i, CHAIN) for i in range(ACCOUNTS)]
        fund(genesis, accounts)
        genesis["app_state"]["blob"]["params"]["gov_max_square_size"] = str(square)
        limit = 32 << 20
        genesis["consensus"]["params"]["block"]["max_bytes"] = str(limit)
        for home in homes:
            (home / "config/genesis.json").write_text(dumps(genesis))
        run_network(homes, kinds, accounts, blocks, loads_, limit)


def run_network(homes, kinds, accounts, blocks, names, limit):
    listen = ports(len(homes))
    ids = [run(h, "comet", "show-node-id") for h in homes]
    book = [f"{i}@127.0.0.1:{p}" for i, p in zip(ids, listen)]
    with ExitStack() as stack:
        nodes = []
        for i, kind in enumerate(kinds):
            others = ",".join(a for j, a in enumerate(book) if j != i)
            if kind == "g":
                options = dict(laddr=f"tcp://127.0.0.1:{listen[i]}", persistent_peers=others,
                               pex=False)
                nodes.append(stack.enter_context(go_node(homes[i], options, height=0)))
            else:
                adopt(homes[i])
                args = [homes[i], *OPEN, f"--validator={homes[i]}/signer",
                        f"--p2p-laddr=127.0.0.1:{listen[i]}", f"--persistent-peers={others}"]
                nodes.append(stack.enter_context(start(*args)))
        for node, kind in zip(nodes, kinds):
            if kind == "r":
                wait("first block", node.ready, 90)
                node.place = node.address
            else:
                node.place = f"127.0.0.1:{node.rpc_port}"
        first = nodes[0].height() + 2
        for name in names:
            begin = nodes[0].height() + 1
            behind = name == "restart"
            # A node that is down cannot take transactions.
            targets = nodes[:-1] if behind else nodes
            with Load(targets, accounts, "full" if behind else name, limit) as load:
                if behind:
                    nodes[-1] = restart(stack, nodes, args, blocks)
                wait(f"{name} blocks", lambda: nodes[0].height() > begin + blocks, 60 * blocks)
            # The accounts go on with what the nodes accepted.
            wait("empty mempools", lambda: all(load.waiting(n) == 0 for n in nodes), 300)
            print(name, load.sent, "transactions,", len(load.errors), "errors", *load.errors[:3])
        last = nodes[0].height() - 1
        rows = [summary(nodes[0], h) for h in range(first, last + 1)]
        kind = {address(h): k for h, k in zip(homes, kinds)}
        late = []
        for row, following in zip(rows, rows[1:]):
            print(row["height"], kind[row["proposer"]], row["time"][11:23], "txs", row["txs"],
                  "size", row["size"], "square", row["square"], "round", following["round"],
                  flush=True)
            if following["round"]:
                late.append(row["height"])
        for node in nodes:
            wait("last block", lambda: node.height() >= last)
        # A Rattle node only serves the last 512 MB of blocks over RPC. The hash of
        # a block covers all blocks before it.
        base = max(int(n.rpc("status")["sync_info"]["earliest_block_height"]) for n in nodes)
        equal(nodes, max(first, base), last)
        print("peak memory in MB:", *(f"{k} {peak(n)}" for k, n in zip(kinds, nodes)))
        full = [r for r in rows if r["size"] > limit * 0.7]
        print(f"{len(rows)} equal blocks, {len(full)} of them full; later rounds at {late}")
        # Four nodes on a small machine miss timeouts, also when all run Go.
        assert len(late) <= int(environ.get("LATE", 0)), late
        if set(names) - {"small"}:
            assert {kind[r["proposer"]] for r in full} == set(kinds)


if __name__ == "__main__":
    main()
