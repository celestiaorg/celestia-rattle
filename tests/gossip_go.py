"""Exchange proposals and transactions with Go nodes by propagation and CAT.

A Go validator is connected to a Rattle probe, and a Go full node only to the
probe. The probe rebuilds each block from the live parts of the validator.

Usage: CELESTIA_APPD=... python3 tests/gossip_go.py
"""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
import base64, json, os, subprocess

from go_node import CHAIN, go_node, run, wait

BIN = "target/celestia-signed"
KEYRING = "--keyring-backend=test"


class Probe:
    def __init__(self, home, go):
        home.mkdir()
        self.log = home / "out.log"
        config = go.home / "config"
        with self.log.open("wb") as out:
            self.proc = subprocess.Popen(
                [BIN, "gossip-probe", str(home), str(config / "genesis.json"),
                 str(config / "priv_validator_key.json"), "--p2p-laddr=127.0.0.1:0",
                 f"--persistent-peers={go.address}", "--addr-book-strict=false",
                 "--allow-duplicate-ip=true"],
                stdin=subprocess.PIPE, stdout=out, stderr=out, text=True)

    def lines(self, word):
        text = self.log.read_text()
        assert self.proc.poll() is None, text[-3000:]
        rows = [s.split() for s in text.splitlines(keepends=True) if s.endswith("\n")]
        return [r[1:] for r in rows if r and r[0] == word]

    def submit(self, tx):
        self.proc.stdin.write(tx.hex() + "\n")
        self.proc.stdin.flush()

    def stop(self):
        self.proc.kill()
        self.proc.wait()


class Account:
    """Signs transfers of the validator, also ahead of the state of the node."""

    def __init__(self, go, tmp):
        self.go, self.tmp = go, tmp
        self.owner = run(go.home, "keys", "show", "validator", "-a", KEYRING)
        self.sequence = 1  # The genesis transaction used 0.

    def transfer(self, amount):
        path = self.tmp / "tx.json"
        path.write_text(run(self.go.home, "tx", "bank", "send", self.owner, self.owner,
                            f"{amount}utia", KEYRING, "--fees=20000utia", "--gas=200000",
                            "--generate-only", f"--node=tcp://127.0.0.1:{self.go.rpc_port}"))
        path.write_text(run(self.go.home, "tx", "sign", str(path), "--from=validator",
                            KEYRING, "--chain-id", CHAIN, "--offline", "--account-number=0",
                            f"--sequence={self.sequence}"))
        self.sequence += 1
        return base64.b64decode(run(self.go.home, "tx", "encode", str(path)))

    def blobs(self, sizes):
        """Send blobs of random bytes to the RPC server of the node."""
        path = self.tmp / "blobs.json"
        space = "0x00010203040506070809"
        blobs = [dict(namespaceID=space, blob="0x" + os.urandom(n).hex()) for n in sizes]
        path.write_text(json.dumps(dict(Blobs=blobs)))
        out = run(self.go.home, "tx", "blob", "pay-for-blob", "--input-file", str(path),
                  "--from=validator", KEYRING, "--chain-id", CHAIN, "--fees=2000000utia",
                  "--gas=60000000", "--yes", "--output=json",
                  f"--node=tcp://127.0.0.1:{self.go.rpc_port}")
        sent = json.loads(out)
        assert sent["code"] == 0, out
        self.sequence += 1
        return sent["txhash"]


def name(tx):
    return sha256(tx).hexdigest().upper()


def send(node, tx):
    sent = node.rpc(f"broadcast_tx_sync?tx=0x{tx.hex()}")
    assert sent["code"] == 0, sent


def committed(go, key):
    def test():
        status = go.rpc(f"tx_status?hash=0x{key}")
        return status if status["status"] == "COMMITTED" else None

    found = wait(f"transaction {key}", test)
    assert found["execution_code"] == 0, found
    return int(found["height"])


def main():
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with go_node(tmp / "go", height=3) as go:
            account = Account(go, tmp)
            probe = Probe(tmp / "probe", go)
            try:
                check(tmp, go, probe, account)
            except BaseException:
                print(probe.log.read_text()[-3000:])
                print((tmp / "go/node.log").read_text()[-3000:])
                raise
            finally:
                probe.stop()


def check(tmp, go, probe, account):
    rebuilt = lambda: probe.lines("rebuilt")
    added = lambda key: [key.lower(), "added"] in [
        [r[0].lower(), r[1]] for r in probe.lines("tx")]
    wait("a live block", lambda: len(rebuilt()) >= 2)

    # From Go to Rattle. The blocks have one part and then many.
    big = 0
    for sizes in ([1000], [60_000], [700_000, 900_000], [1_900_000]):
        key = account.blobs(sizes)
        wait("transaction from Go", lambda: added(key))
        big = committed(go, key)
    # From Rattle to Go, faster than blocks.
    keys = []
    for amount in range(1, 6):
        tx = account.transfer(amount)
        probe.submit(tx)
        keys.append(name(tx))
    heights = [committed(go, key) for key in keys]
    assert heights == sorted(heights), heights

    # A Go node that only knows the probe gets the live proposal from it, and
    # its transactions reach the validator through it.
    address = probe.lines("peer")[0][0]
    options = dict(persistent_peers=address, pex=False)
    genesis = tmp / "go/config/genesis.json"
    with go_node(tmp / "full", options, genesis=genesis, height=3) as full:
        def proposal():
            state = full.rpc("dump_consensus_state")["round_state"]
            block = state.get("proposal_block")
            return block and (int(state["height"]), block["header"])

        height, header = wait("proposal in the Go full node", proposal)
        wait("commit", lambda: go.height() >= height)
        theirs = go.rpc(f"block?height={height}")["block"]["header"]
        assert header == theirs, (header, theirs)
        tx = account.transfer(100)
        send(full, tx)
        wait("transaction from the full node", lambda: added(name(tx)))
        committed(go, name(tx))
        tx = account.transfer(101)
        send(go, tx)
        found = lambda: full.rpc(f"tx_status?hash=0x{name(tx)}")["status"] == "PENDING"
        wait("transaction in the full node", found)

    last = max(big, *heights)
    wait("applied blocks", lambda: int(probe.lines("applied")[-1][0]) > last)
    sleep(1)
    rows = rebuilt()
    wait("commit", lambda: go.height() >= int(rows[-1][0]))
    for height, block, total, root, size, compact in rows:
        theirs = go.rpc(f"block?height={height}")["block_id"]
        assert block.upper() == theirs["hash"], height
        assert (int(total), root.upper()) == (
            theirs["parts"]["total"], theirs["parts"]["hash"]), height
        assert compact == "compact=true", (height, compact)
    numbers = [int(r[0]) for r in rows]
    assert numbers == list(range(numbers[0], numbers[-1] + 1)), numbers
    most = max(int(r[2]) for r in rows)
    assert most > 28 and big in numbers, (most, big, numbers)
    print(f"Rebuilt all {len(rows)} live blocks of up to {most} parts, "
          "and exchanged transactions with two Go nodes")


if __name__ == "__main__":
    main()
