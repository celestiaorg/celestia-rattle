"""Follow a Go validator with the consensus reactor, and serve a Go full node.

Usage: CELESTIA_APPD=... python3 tests/bft_go.py
"""

from base64 import b64decode
from contextlib import contextmanager
from pathlib import Path
from shutil import copy
from tempfile import TemporaryDirectory
import json, re, subprocess

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from go_node import CHAIN, configure, create, go_node, run, wait

BIN = "target/celestia-signed"
LEGACY = dict(enable_legacy_block_prop=True, disable_propagation_reactor=True)


def go(home, legacy=True, peers="", **options):
    """celestia-appd turns the old block channel off without the bypass flag."""
    p2p = dict(pex=False, persistent_peers=peers)
    if legacy:
        configure(home / "config/config.toml", "consensus", **LEGACY)
    args = ["--bypass-config-overrides"] if legacy else []
    return go_node(home, p2p, args=args, **options)


def two_validators(home, other):
    """A chain whose second validator has a sixth of the power and is offline."""
    create(home)
    run(other, "init", "other", "--chain-id", CHAIN)
    key, keyring = run(other, "comet", "show-validator"), "--keyring-backend=test"
    run(home, "keys", "add", "other", keyring)
    owner = run(home, "keys", "show", "other", "-a", keyring)
    run(home, "genesis", "add-genesis-account", owner, "1000000000000000utia")
    run(
        home, "genesis", "gentx", "other", "1000000000utia", "--fees=500utia", keyring,
        "--chain-id", CHAIN, "--commission-rate=0.2", "--commission-max-rate=1.0",
        "--commission-max-change-rate=1.0", f"--pubkey={key}", "--moniker=other",
        f"--output-document={home}/config/gentx/gentx-other.json",
    )
    run(home, "genesis", "collect-gentxs")


class Follower:
    def __init__(self, proc, home):
        self.proc, self.home = proc, home

    def lines(self):
        assert self.proc.poll() is None, (self.home / "err").read_text()[-2000:]
        return (self.home / "out").read_text().splitlines()

    def blocks(self):
        rows = [line.split() for line in self.lines()[1:]]
        return {int(r[0]): (r[1], r[2], int(r[3])) for r in rows if len(r) == 4}


@contextmanager
def follow(home, node, *args):
    home.mkdir()
    keys = node.rpc("validators?height=1")["validators"]
    keys = [(b64decode(v["pub_key"]["value"]).hex(), v["voting_power"]) for v in keys]
    version = node.rpc("header?height=1")["header"]["version"]["app"]
    command = [
        BIN, "bft-follow", str(home), CHAIN, version,
        ",".join(f"{k}:{p}" for k, p in keys), f"--persistent-peers={node.address}",
        "--addr-book-strict=false", "--allow-duplicate-ip=true",
        "--p2p-laddr=tcp://127.0.0.1:0", *args,
    ]
    with (home / "out").open("wb") as out, (home / "err").open("wb") as err:
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=out, stderr=err)
        try:
            yield Follower(proc, home)
        finally:
            proc.kill()
            proc.wait()


def content(node):
    """Go did not disconnect us, and nothing that we sent was invalid."""
    log = re.sub("\x1b\\[[0-9;]*m", "", node.log.read_text())
    bad = [line[:500] for line in log.splitlines() if " ERR " in line]
    assert not bad, bad[:3]


def compare(node, blocks):
    for height, (block, root, _) in blocks.items():
        ours = {"hash": block, "parts": {"total": 1, "hash": root}}
        theirs = node.rpc(f"block?height={height}")["block_id"]
        ours["parts"]["total"] = theirs["parts"]["total"]
        assert ours == theirs, height
    assert sorted(blocks) == list(range(1, len(blocks) + 1))


def field(tag, value):
    size, out = len(value), b""
    while size > 127:
        out += bytes([size & 127 | 128])
        size >>= 7
    return bytes([tag * 8 + 2]) + out + bytes([size]) + value


def double_vote(home, height, fill):
    """A prevote of a validator for a block that does not exist."""
    key = json.loads((home / "config/priv_validator_key.json").read_text())
    secret = Ed25519PrivateKey.from_private_bytes(b64decode(key["priv_key"]["value"])[:32])
    parts = field(2, b"\x08\x01" + field(2, fill * 32))
    block = field(1, fill * 32) + parts
    # CanonicalVote: type, height as sfixed64, block, time and chain.
    time = b"\x08\x80\xb2\xe4\xc5\x06"
    doc = b"\x08\x01\x11" + height.to_bytes(8, "little") + field(4, block)
    doc += field(5, time) + field(6, CHAIN.encode())
    signature = secret.sign(bytes([len(doc)]) + doc)
    # The powers sort the validators, so this one has index 1.
    vote = b"\x08\x01\x10" + bytes([height]) + field(4, block) + field(5, time)
    vote += field(6, bytes.fromhex(key["address"])) + b"\x38\x01"
    return vote + field(8, signature)


def main():
    with TemporaryDirectory() as temp:
        temp = Path(temp)
        two_validators(temp / "go", temp / "other")
        # Go refuses larger blocks while the old channel is on.
        genesis = temp / "go/config/genesis.json"
        doc = json.loads(genesis.read_text())
        doc["consensus"]["params"]["block"]["max_bytes"] = str(8 << 20)
        genesis.write_text(json.dumps(doc))
        with go(temp / "go", height=6) as node:
            with follow(temp / "ours", node, "--legacy-blocks=true") as ours:
                # Old blocks come from the block store, then new ones live.
                wait("old blocks", lambda: len(ours.blocks()) >= 5)
                tip = node.height() + 5
                wait("new blocks", lambda: len(ours.blocks()) >= tip, 120)
                compare(node, ours.blocks())
                assert len(node.peers()) == 1
                print(f"followed Go to height {len(ours.blocks())}")

                # A Go node that knows only us must get everything from us.
                run(temp / "go2", "init", "second", "--chain-id", CHAIN)
                copy(genesis, temp / "go2/config/genesis.json")
                peer = ours.lines()[0]
                with go(temp / "go2", peers=peer, height=node.height()) as second:
                    log = second.log
                    wait("consensus", lambda: "SwitchToConsensus" in log.read_text())
                    tip = second.height() + 5
                    wait("served blocks", lambda: second.height() >= tip, 120)
                    for height in range(1, tip + 1):
                        path = f"block?height={height}"
                        assert node.rpc(path) == second.rpc(path)
                    assert [p["node_info"]["id"] for p in second.peers()] == [
                        peer.split("@")[0]]
                    content(second)
                    print(f"a Go node followed us to height {tip}")

                content(node)
                # Go must accept our evidence, and we its block with it.
                votes = [double_vote(temp / "other", 3, b) for b in (b"\1", b"\2")]
                ours.proc.stdin.write(b" ".join(v.hex().encode() for v in votes) + b"\n")
                ours.proc.stdin.flush()
                found = wait("evidence in a block", lambda: next(
                    (h for h, b in ours.blocks().items() if b[2]), None))
                block = node.rpc(f"block?height={found}")["block"]
                [item] = block["evidence"]["evidence"]
                assert item["value"]["vote_a"]["height"] == "3", item
                compare(node, ours.blocks())
                rounds = [node.rpc(f"commit?height={h}") for h in range(1, found)]
                rounds = [r["signed_header"]["commit"]["round"] for r in rounds]
                assert any(rounds), "the offline proposer had no turn"
                print(f"Go committed our evidence in block {found}")

        create(temp / "plain")
        with go(temp / "plain", legacy=False, height=2) as node:
            with follow(temp / "votes", node) as ours:
                # Without the propagation reactor there are votes but no blocks.
                tip = node.height() + 5
                wait("Go", lambda: node.height() >= tip)
                assert len(node.peers()) == 1 and not ours.blocks()
                content(node)
                print("stayed connected without the block channel")


main()
