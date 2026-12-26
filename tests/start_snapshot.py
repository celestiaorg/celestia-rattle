"""Make snapshots of several chunks with the start command, also after a crash.

Usage: CELESTIA_APPD=... python3 tests/start_snapshot.py [ACCOUNTS]
"""

from pathlib import Path
from random import Random
from shutil import copy
from tempfile import TemporaryDirectory
import json
import sys

from go_node import create, go_node, wait
from p2p_state_sync import trust
from p2p_sync import app_hash, same_hashes
from start_node import options, start

STEP = 5
ALPHABET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def bech32(prefix, data):
    bits = "".join(f"{b:08b}" for b in data)
    words = [int(bits[i:i + 5].ljust(5, "0"), 2) for i in range(0, len(bits), 5)]
    state = 1
    for word in [*(ord(c) >> 5 for c in prefix), 0, *(ord(c) & 31 for c in prefix),
                 *words, *[0] * 6]:
        top = state >> 25
        state = (state & 0x1FFFFFF) << 5 ^ word
        for i, constant in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA,
                                      0x3D4233DD, 0x2A1462B3)):
            state ^= constant if top >> i & 1 else 0
    words += [(state ^ 1) >> 5 * (5 - i) & 31 for i in range(6)]
    return prefix + "1" + "".join(ALPHABET[w] for w in words)


def fill(path, count):
    """Give the genesis many accounts, so that the state fills a few chunks."""
    genesis = json.loads(path.read_text())
    accounts, bank = genesis["app_state"]["auth"]["accounts"], genesis["app_state"]["bank"]
    random = Random(1)
    for _ in range(count):
        address = bech32("celestia", random.randbytes(20))
        amount = str(random.randrange(1, 10**9))
        accounts.append({"@type": "/cosmos.auth.v1beta1.BaseAccount", "address": address,
                         "pub_key": None, "account_number": "0", "sequence": "0"})
        bank["balances"].append(
            {"address": address, "coins": [{"denom": "utia", "amount": amount}]})
    bank["supply"] = []
    # Large values fill the chunks sooner than more accounts.
    for i in range(count // 300):
        name = f"utest{i}"
        bank["denom_metadata"].append(
            {"description": random.randbytes(100_000).hex(), "base": name, "display": name,
             "denom_units": [{"denom": name, "exponent": 0, "aliases": []}],
             "name": name, "symbol": name, "uri": "", "uri_hash": ""})
    path.write_text(json.dumps(genesis))


def chunks(home, height):
    path = home / f"data/snapshots/{height}/3"
    names = sorted(int(p.name) for p in path.glob("[0-9]*"))
    return [(path / str(i)).read_bytes() for i in names]


def main(accounts=30_000):
    app = {"state-sync": {"snapshot-interval": STEP, "snapshot-keep-recent": 0}}
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        create(tmp / "go")
        genesis = tmp / "go/config/genesis.json"
        fill(genesis, accounts)
        home = tmp / "node"
        (home / "config").mkdir(parents=True)
        copy(genesis, home / "config")
        with go_node(tmp / "go", app_options=app, height=STEP + 1) as go:
            args = [*options(go), f"--snapshot-interval={STEP}"]
            staged = lambda: [*(home / "data/snapshots").glob(".rattle-*/0")]
            with start(home, *args):
                wait("unfinished snapshot", staged, 120)
            assert staged(), "the snapshot was complete before the crash"
            with start(home, *args) as node:
                wait("RPC", node.ready, 120)
                made = lambda: [s for s in node.text().splitlines() if "made a snap" in s]
                wait("snapshot", made, 60)
                height = int(made()[0].split()[-4])
                expected = lambda: chunks(tmp / "go", height)
                wait("snapshot of Go", expected)
                wait("later snapshot", lambda: go.height() >= height + STEP + 2)
                assert len(expected()) > 1
                assert chunks(home, height) == expected()
                print(height, [len(c) for c in expected()], "bytes of Go matched")
                assert not [p for p in staged() if f"-{height}/" in str(p)]

                # A new Go node restores these chunks.
                line = [s for s in node.text().splitlines() if s.startswith("peer ")][-1]
                _, servers, number, header = (s.split("=")[1] for s in trust(go, 2))
                sync = dict(enable=True, rpc_servers=servers, trust_height=int(number),
                            trust_hash=header, trust_period="1h0m0s", discovery_time="5s")
                peer = dict(persistent_peers=line.split()[1], pex=False)
                tip = app_hash(node, go)
                with go_node(tmp / "c", peer, sync_options=sync, height=tip,
                             genesis=genesis) as c:
                    base = int(c.rpc("status")["sync_info"]["earliest_block_height"])
                    assert base > STEP, base
                    same_hashes(go, c, base, tip)
    print(f"Go restored height {base - 1} from Rattle")


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
