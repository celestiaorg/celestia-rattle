"""State sync the start command from Go, serve a snapshot, and prune.

Usage: CELESTIA_APPD=... python3 tests/start_state_sync.py
"""

from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from go_node import go_node, wait
from p2p_state_sync import STEP, snapshot_height, trust
from p2p_sync import app_hash, same_hashes, send
from start_node import options, start


def main():
    app = {"state-sync": {"snapshot-interval": STEP, "snapshot-keep-recent": 2}}
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with go_node(tmp / "go", app_options=app, height=2) as go:
            send(go, 1)
            wait("Go snapshot", lambda: go.height() >= 2 * STEP + 3)
            args = [*options(go), *trust(go, 2), f"--snapshot-interval={STEP}",
                    "--rpc-blocks=6", "--keep-versions=20"]
            home = tmp / "a"
            home.mkdir()
            with start(home, *args) as a:
                wait("RPC", a.ready)
                first = snapshot_height(home)
                assert first >= STEP and first % STEP == 0, first
                wait("catch up", lambda: a.height() >= go.height() - 1)
                same_hashes(go, a, max(first + 1, a.height() - 4), app_hash(a, go))
            # A restart needs no snapshot, and memory stays bounded.
            with start(home, *args) as a:
                wait("RPC", a.ready)
                wait("later blocks", lambda: a.height() >= first + 3 * STEP + 2, 120)
                tip = app_hash(a, go)
                same_hashes(go, a, tip - 4, tip)
                sync = a.rpc("status")["sync_info"]
                height = int(sync["latest_block_height"])
                assert int(sync["earliest_block_height"]) == height - 5, sync
                log = (home / "node.log").read_text()
                assert log.count("looking for snapshots") == 1
                # Another node restores a snapshot that this one made.
                line = [s for s in log.splitlines() if s.startswith("peer ")][-1]
                other = tmp / "b"
                other.mkdir()
                only = [f"--persistent-peers={line.split()[1]}", *args[1:],
                        "--max-outbound-peers=0", "--max-inbound-peers=0"]
                with start(other, *only) as b:
                    wait("RPC", b.ready)
                    second = snapshot_height(other)
                    assert second > first
                    wait("catch up", lambda: b.height() >= a.height() - 1)
                    same_hashes(go, b, b.height() - 1, app_hash(b, go))
            # A snapshot from a directory needs no peer that offers it.
            kept = tmp / "go/data/snapshots"
            third = max(int(p.name) for p in kept.iterdir() if p.name.isdigit())
            wait("proof of the snapshot", lambda: go.height() >= third + 2)
            local = tmp / "c"
            local.mkdir()
            copy = tmp / "copy"
            copytree(kept / str(third) / "3", copy)
            args = [*options(go), *trust(go, third), f"--snapshot-dir={copy}"]
            with start(local, *args) as c:
                wait("RPC", c.ready)
                assert snapshot_height(local) == third
                assert "looking for snapshots" not in (local / "node.log").read_text()
                wait("catch up", lambda: c.height() >= go.height() - 1)
                same_hashes(go, c, third + 1, app_hash(c, go))
            print(f"Restored height {first} from Go and {second} from Rattle")


if __name__ == "__main__":
    main()
