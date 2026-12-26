"""Block sync a Rattle node from a Go validator and compare every app hash.

Usage: CELESTIA_APPD=... python3 tests/p2p_sync.py
"""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
import base64, json, subprocess

from go_node import CHAIN, go_node, run, wait

BIN = "target/celestia-signed"


class Rattle:
    def __init__(self, proc, address):
        self.proc, self.address = proc, address

    def rpc(self, path):
        with urlopen(f"http://{self.address}/{path}", timeout=10) as r:
            return json.load(r)["result"]

    def height(self):
        info = self.rpc("abci_info")["response"]
        return int(info.get("last_block_height", 0))


@contextmanager
def rattle(home, *args):
    home.mkdir(exist_ok=True)
    with (home / "node.log").open("ab") as log:
        start = log.tell()
        proc = subprocess.Popen(
            [BIN, "observe-http", "0", str(home / "chain.log"), f"--p2p-home={home}",
             "--addr-book-strict=false",
             "--allow-duplicate-ip=true", *args],
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log,
        )

        def lines():
            assert proc.poll() is None, (home / "node.log").read_text()[-2000:]
            text = (home / "node.log").read_text()[start:].rpartition("\n")[0].splitlines()
            return [s for s in text if s.startswith("127.0.0.1:")]

        try:
            yield Rattle(proc, wait("Rattle RPC", lines)[0])
        finally:
            proc.kill()
            proc.wait()


def send(go, amount):
    """Commit a transfer and a blob, so that blocks are not all empty."""
    keyring = "--keyring-backend=test"
    owner = run(go.home, "keys", "show", "validator", "-a", keyring)
    transfer = ["bank", "send", owner, owner, f"{amount}utia"]
    blob = ["blob", "pay-for-blob", "0x00010203040506070809", "0x" + "ab" * 3000,
            "--from=validator"]
    for command in (transfer, blob):
        out = run(
            go.home, "tx", *command, keyring, "--chain-id", CHAIN,
            "--fees=20000utia", "--gas=200000", "--yes", "--output=json",
            f"--node=tcp://127.0.0.1:{go.rpc_port}",
        )
        sent = json.loads(out)
        assert sent["code"] == 0, out

        def committed():
            status = go.rpc(f"tx_status?hash=0x{sent['txhash']}")
            return status if status["status"] == "COMMITTED" else None

        found = wait("transaction", committed)
        assert found["execution_code"] == 0, found
        # The next transaction needs the sequence from the state after this
        # block. Go reports a block as committed before it commits this state.
        wait("state", lambda: int(go.rpc("abci_info")["response"]["last_block_height"])
             >= int(found["height"]))


def same_hashes(go, node, first, last):
    for h in range(first, last + 1):
        ours, theirs = (n.rpc(f"block?height={h}") for n in (node, go))
        assert ours["block"]["header"] == theirs["block"]["header"], h
        assert ours["block_id"] == theirs["block_id"], h


def app_hash(node, go):
    """Our state after a block is what Go's next header commits to."""
    info = node.rpc("abci_info")["response"]
    height = int(info["last_block_height"])
    wait("next Go block", lambda: go.height() > height)
    ours = base64.b64decode(info["last_block_app_hash"]).hex().upper()
    theirs = go.rpc(f"block?height={height + 1}")["block"]["header"]["app_hash"]
    assert ours == theirs, (height, ours, theirs)
    return height


def main():
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with go_node(tmp / "go", height=3) as go:
            genesis = f"--genesis={tmp}/go/config/genesis.json"
            send(go, 1)
            peer = f"--persistent-peers={go.address}"
            target = go.height() + 2
            with rattle(tmp / "a", genesis, peer, "--p2p-laddr=127.0.0.1:0") as a:
                wait("first sync", lambda: a.height() >= target)
                same_hashes(go, a, 1, target)
                reached = app_hash(a, go)
                info = a.rpc("net_info")
                assert info["n_peers"] == "1" and info["listening"], info
            send(go, 2)
            wait("more Go blocks", lambda: go.height() > reached + 4)
            with rattle(tmp / "a", genesis, peer, "--p2p-laddr=127.0.0.1:0") as a:
                line = [s for s in (tmp / "a/node.log").read_text().splitlines()
                        if s.startswith("peer ")][-1]
                address = line.split()[1]
                wait("catch up", lambda: a.height() >= go.height() - 1)
                again = app_hash(a, go)
                assert again > reached
                # A second node gets its blocks from the first one only.
                with rattle(tmp / "b", genesis, f"--persistent-peers={address}",
                            "--max-outbound-peers=0", "--max-inbound-peers=0") as b:
                    wait("second node", lambda: b.height() >= again)
                    same_hashes(go, b, 1, again)
                    app_hash(b, go)
                # So does a new Go node.
                options = dict(persistent_peers=address, pex=False)
                with go_node(tmp / "c", options, genesis=genesis.split("=")[1],
                             height=again) as c:
                    same_hashes(go, c, 1, again)
            print(f"Synced {again} blocks, also after a restart and from Rattle to Go")


if __name__ == "__main__":
    main()
