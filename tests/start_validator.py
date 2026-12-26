"""Validate with the start command, alone and together with Go validators.

Usage: CELESTIA_APPD=... python3 tests/start_validator.py [SECONDS]
"""

from base64 import b64decode, b64encode
from contextlib import ExitStack
from json import dumps, load, loads
from pathlib import Path
from random import Random
from shutil import copy
from sys import argv
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.request import Request, urlopen
import subprocess

from go_node import CHAIN, go_node, ports, run, wait
from p2p_sync import BIN, send
from start_node import start

KEYRING = "--keyring-backend=test"
OPEN = ["--addr-book-strict=false", "--allow-duplicate-ip=true", "--rpc-port=0"]


def network(tmp, count):
    """Homes of validators with equal power, made by celestia-appd."""
    homes = [tmp / f"v{i}" for i in range(count)]
    first = homes[0]
    for i, home in enumerate(homes):
        run(home, "init", f"v{i}", "--chain-id", CHAIN)
        name = "validator" if i == 0 else f"v{i}"
        run(first, "keys", "add", name, KEYRING)
        owner = run(first, "keys", "show", name, "-a", KEYRING)
        run(first, "genesis", "add-genesis-account", owner, "1000000000000000utia")
    (first / "config/gentx").mkdir()
    for i, home in enumerate(homes):
        run(first, "genesis", "gentx", "validator" if i == 0 else f"v{i}",
            "5000000000utia", "--fees=500utia", KEYRING, "--chain-id", CHAIN,
            "--commission-rate=0.2", "--commission-max-rate=1.0",
            "--commission-max-change-rate=1.0", f"--moniker=v{i}",
            f"--pubkey={run(home, 'comet', 'show-validator')}",
            f"--output-document={first}/config/gentx/gentx-{i}.json")
    run(first, "genesis", "collect-gentxs")
    for home in homes[1:]:
        copy(first / "config/genesis.json", home / "config")
    return homes


def adopt(home):
    """Give the key of a Go home to a Rattle validator."""
    subprocess.run([BIN, "validator-import", home / "signer", CHAIN,
                    home / "config/priv_validator_key.json",
                    home / "data/priv_validator_state.json"],
                   check=True, stdout=subprocess.DEVNULL)


def peer(node):
    lines = [s for s in node.text().splitlines() if s.startswith("peer ")]
    assert node.proc.poll() is None, node.text()[-3000:]
    return lines[-1].split()[1] if lines else None


def equal(nodes, first, last):
    """Compare whole headers and block IDs between nodes."""
    for height in range(first, last + 1):
        blocks = [n.rpc(f"block?height={height}") for n in nodes]
        for b in blocks[1:]:
            assert b["block_id"] == blocks[0]["block_id"], height
            assert b["block"]["header"] == blocks[0]["block"]["header"], height


def alone(tmp):
    """One Rattle validator makes a chain that a Go full node accepts."""
    home, = network(tmp, 1)
    adopt(home)
    args = [*OPEN, f"--validator={home}/signer", "--p2p-laddr=127.0.0.1:0"]
    with start(home, *args) as node:
        wait("first block", node.ready)
        wait("three blocks", lambda: node.height() >= 3)
        address = wait("address", lambda: peer(node))
        genesis = home / "config/genesis.json"
        follower = dict(persistent_peers=address, pex=False)
        with go_node(tmp / "go", follower, height=3, genesis=genesis) as go:
            node.rpc_port = node.address.split(":")[1]
            node.home = home
            send(node, 1)
            target = node.height() + 2
            wait("Go follows", lambda: go.height() >= target)
            equal([node, go], 1, target)
            signed = go.rpc(f"validators?height={target}")["validators"]
            assert len(signed) == 1
    print(f"A Go node accepted {target} blocks of a Rattle validator")
    return home, args


def signers(node, height):
    """Which validators the commit in the next block counts."""
    commit = node.rpc(f"block?height={height + 1}")["block"]["last_commit"]
    return [s["validator_address"] for s in commit["signatures"] if s["block_id_flag"] == 2]


def address(home):
    return load((home / "config/priv_validator_key.json").open())["address"]


def together(tmp, seconds):
    """Two Go and two Rattle validators. Three of four must sign each block, so
    a Rattle validator that disagrees or stays down soon stops the chain."""
    homes = network(tmp, 4)
    go_ports = ports(4)
    ours = homes[2:]
    for home in ours:
        adopt(home)
    ids = [run(h, "comet", "show-node-id") for h in homes]
    book = [f"{i}@127.0.0.1:{p}" for i, p in zip(ids, go_ports)]

    # Old blocks leave the memory of the nodes during the test.
    window = "--rpc-blocks=20"

    def rattle(i):
        others = ",".join(a for j, a in enumerate(book) if j != i)
        return start(homes[i], *OPEN, f"--validator={homes[i]}/signer",
                     f"--p2p-laddr=127.0.0.1:{go_ports[i]}", f"--persistent-peers={others}",
                     window)

    random = Random(5)
    with ExitStack() as stack:
        goes = []
        for i in range(2):
            others = ",".join(a for j, a in enumerate(book) if j != i)
            options = dict(laddr=f"tcp://127.0.0.1:{go_ports[i]}", persistent_peers=others,
                           pex=False)
            goes.append(stack.enter_context(go_node(homes[i], options, height=0)))
        nodes = {i: rattle(i) for i in (2, 3)}
        live = {i: n.__enter__() for i, n in nodes.items()}
        try:
            for node in live.values():
                wait("first block", node.ready, 90)
            begin = goes[0].height()
            end = monotonic() + seconds
            crashes = 0
            amount = 0
            while monotonic() < end:
                amount += 1
                send(goes[0], amount)
                # Kill one validator at a random moment and start it again.
                victim = random.choice((2, 3))
                sleep(random.random() * 4)
                nodes[victim].__exit__(None, None, None)
                crashes += 1
                sleep(random.random() * 3)
                nodes[victim] = rattle(victim)
                live[victim] = nodes[victim].__enter__()
                wait("restart", live[victim].ready)
                height = goes[0].height()
                try:
                    wait("progress", lambda: live[victim].height() >= height + 2, 90)
                except AssertionError:
                    print(f"no progress after crash {crashes}, of v{victim}")
                    for i, node in live.items():
                        print(f"log of v{i}:", node.text()[-3000:])
                    print("Go:", goes[0].rpc("consensus_state")["round_state"])
                    raise
            height = goes[1].height() + 2
            everyone = [*goes, *live.values()]
            for node in everyone:
                wait("last height", lambda: node.height() > height)
            # The hash of a block covers all blocks before it.
            equal(everyone, max(begin, height - 12), height)
            # Every validator proposes and signs, also after its crashes.
            for home in homes:
                signed = [h for h in range(height - 7, height) if address(home) in signers(goes[0], h)]
                assert signed, address(home)
            proposers = {goes[0].rpc(f"block?height={h}")["block"]["header"]["proposer_address"]
                         for h in range(begin, height)}
            assert proposers == {address(h) for h in homes}, proposers
            evidence = [h for h in range(begin, height)
                        if goes[0].rpc(f"block?height={h}")["block"]["evidence"]["evidence"]]
            assert not evidence, evidence
            for i in range(2):
                text = (homes[i] / "node.log").read_text()
                assert "wrong signature" not in text
        finally:
            for node in nodes.values():
                node.__exit__(None, None, None)
    print(f"Four validators made {height} blocks, with {crashes} crashes")


def main():
    seconds = int(argv[1]) if len(argv) > 1 else 60
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for name in ("alone", "together"):
            (tmp / name).mkdir()
        alone(tmp / "alone")
        together(tmp / "together", seconds)


if __name__ == "__main__":
    main()
