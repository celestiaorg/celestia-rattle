"""State sync a Rattle node from Go snapshots, and another one from it.

Usage: CELESTIA_APPD=... python3 tests/p2p_state_sync.py
"""

from pathlib import Path
from tempfile import TemporaryDirectory

from go_node import CHAIN, go_node, wait
from p2p_sync import app_hash, rattle, same_hashes, send

STEP = 5


def snapshot_height(node):
    text = (node / "node.log").read_text()
    found = [s for s in text.splitlines() if s.startswith("restored the state")]
    return int(found[-1].split()[-1])


def trust(go, height):
    header = go.rpc(f"block?height={height}")["block_id"]["hash"]
    # Two names for one server. A real node needs independent servers.
    servers = f"127.0.0.1:{go.rpc_port},localhost:{go.rpc_port}"
    return [f"--chain-id={CHAIN}", f"--rpc-servers={servers}",
            f"--trust-height={height}", f"--trust-hash={header}"]


def main():
    options = {"state-sync": {"snapshot-interval": STEP, "snapshot-keep-recent": 2}}
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with go_node(tmp / "go", app_options=options, height=2) as go:
            send(go, 1)
            wait("Go snapshot", lambda: go.height() >= 2 * STEP + 3)
            args = [*trust(go, 2), "--p2p-laddr=127.0.0.1:0",
                    f"--snapshot-interval={STEP}"]
            peer = f"--persistent-peers={go.address}"
            with rattle(tmp / "a", *args, peer) as a:
                start = snapshot_height(tmp / "a")
                assert start >= STEP and start % STEP == 0, start
                wait("catch up", lambda: a.height() >= go.height() - 1)
                tip = app_hash(a, go)
                same_hashes(go, a, start + 1, tip)
            # The checkpoint and the log are enough to go on.
            with rattle(tmp / "a", *args, peer) as a:
                next_snapshot = (tip // STEP + 1) * STEP
                wait("later blocks", lambda: a.height() >= next_snapshot + 3)
                same_hashes(go, a, start + 1, app_hash(a, go))
                # Go made the same file, so peers can take chunks from both.
                chunk = f"data/snapshots/{next_snapshot}/3/0"
                made = "made a snapshot at height " + str(next_snapshot)
                wait("snapshot", lambda: made in (tmp / "a/node.log").read_text())
                assert (tmp / "a" / chunk).read_bytes() == (tmp / "go" / chunk).read_bytes()
                log = (tmp / "a/node.log").read_text()
                assert log.count("looking for snapshots") == 1
                address = [s for s in log.splitlines() if s.startswith("peer ")][-1]
                only = f"--persistent-peers={address.split()[1]}"
                with rattle(tmp / "b", *args, only, "--max-outbound-peers=0",
                            "--max-inbound-peers=0") as b:
                    second = snapshot_height(tmp / "b")
                    assert second > start
                    wait("catch up", lambda: b.height() >= max(second + 1, a.height() - 1))
                    tip = app_hash(b, go)
                    same_hashes(go, b, second + 1, tip)
                # A new Go node restores a snapshot that Rattle made.
                _, servers, height, header = (s.split("=")[1] for s in args[:4])
                sync = dict(enable=True, rpc_servers=servers, trust_height=int(height),
                            trust_hash=header, trust_period="1h0m0s",
                            discovery_time="5s")
                options = dict(persistent_peers=address.split()[1], pex=False)
                with go_node(tmp / "c", options, sync_options=sync, height=tip,
                             genesis=tmp / "go/config/genesis.json") as c:
                    base = int(c.rpc("status")["sync_info"]["earliest_block_height"])
                    assert base > start, base
                    same_hashes(go, c, base, tip)
            print(f"Restored height {start} from Go and {second} from Rattle,"
                  f" then followed to {tip}. Go restored height {base - 1} from Rattle")


if __name__ == "__main__":
    main()
