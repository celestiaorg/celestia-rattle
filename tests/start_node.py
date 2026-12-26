"""Follow a Go validator with the start command, also after many crashes.

Usage: CELESTIA_APPD=... python3 tests/start_node.py
"""

from contextlib import contextmanager
from pathlib import Path
from random import Random
from shutil import copy, copytree
from tempfile import TemporaryDirectory
from time import sleep
import subprocess

from go_node import go_node, wait
from p2p_sync import BIN, Rattle, app_hash, same_hashes, send


@contextmanager
def start(home, *args):
    """Yield a node whose RPC address appears once it can serve blocks."""
    with (home / "node.log").open("ab") as log:
        begin = log.tell()
        proc = subprocess.Popen([BIN, "start", f"--home={home}", *args],
                                stdout=subprocess.DEVNULL, stderr=log)
        node = Rattle(proc, None)

        def text():
            # The last line can be incomplete.
            return (home / "node.log").read_text()[begin:].rpartition("\n")[0]

        def ready():
            assert proc.poll() is None, text()[-2000:]
            found = [s for s in text().splitlines() if s.startswith("rpc ")]
            node.address = found[0].split()[1] if found else None
            return found

        node.text, node.ready = text, ready
        try:
            yield node
        except BaseException:
            print(f"log of {home}:\n{text()[-3000:]}")
            raise
        finally:
            proc.kill()
            proc.wait()


def options(go):
    return [f"--persistent-peers={go.address}", "--addr-book-strict=false",
            "--allow-duplicate-ip=true", "--p2p-laddr=127.0.0.1:0", "--rpc-port=0"]


def cut(home, count):
    """Remove the end of the newest state log, as if a crash had lost it."""
    path = max((home / "data/state").glob("log-*"))
    with path.open("r+b") as f:
        f.truncate(max(path.stat().st_size - count, 0))


def main():
    random = Random(7)
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with go_node(tmp / "go", height=3) as go:
            home = tmp / "node"
            (home / "config").mkdir(parents=True)
            copy(tmp / "go/config/genesis.json", home / "config")
            args = options(go)
            for amount in range(1, 5):
                send(go, amount)
            wait("Go blocks", lambda: go.height() >= 25, 120)
            # Stop at random moments of the catch-up.
            for _ in range(25):
                with start(home, *args, "--rpc-blocks=4"):
                    sleep(random.uniform(0.02, 0.5))
            with start(home, *args) as node:
                wait("RPC", node.ready)
                wait("catch up", lambda: node.height() >= go.height() - 1)
                same_hashes(go, node, 1, node.height())
                reached = app_hash(node, go)
                status = node.rpc("status")
                assert status["sync_info"]["earliest_block_height"] == "1", status
                assert int(node.rpc("net_info")["n_peers"]) == 1
            # The state log can lose blocks that are stored elsewhere.
            crash = tmp / "crash"
            for loss in (1, 40, 1000):
                copytree(home, crash)
                cut(crash, loss)
                with start(crash, *args) as node:
                    wait("RPC", node.ready)
                    text = node.text()
                    if "again" in text:
                        break
                subprocess.run(["rm", "-r", crash], check=True)
            assert "executing the stored block" in text, text
            # Damage before the end is an error, never a silent repair.
            path = min((home / "data/results").iterdir())
            data = bytearray(path.read_bytes())
            data[len(data) // 2] ^= 1
            broken = tmp / "broken"
            copytree(home, broken)
            (broken / "data/results" / path.name).write_bytes(data)
            with start(broken, *args) as node:
                node.proc.wait(60)
                assert node.proc.returncode, node.text()
            print(f"Followed {reached} blocks through 25 crashes")


if __name__ == "__main__":
    main()
