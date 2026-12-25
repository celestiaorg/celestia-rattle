"""Keep the Rattle switch connected to a real Go node in both dial directions.

Usage: CELESTIA_APPD=... python3 tests/p2p_probe.py [SECONDS]
"""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import json, subprocess, sys, threading

from go_node import CHAIN, go_node, ports, run, wait

BIN = "target/celestia-signed"


@contextmanager
def probe(home, *args):
    proc = subprocess.Popen(
        [BIN, "p2p-probe", str(home), CHAIN, "--p2p-laddr=127.0.0.1:0", "--report=1",
         "--addr-book-strict=false", "--allow-duplicate-ip=true", *args],
        stdout=subprocess.PIPE, stderr=(home / "probe.log").open("ab"), text=True,
    )
    reports = []
    proc.address = proc.stdout.readline().strip()
    assert "@" in proc.address, (home / "probe.log").read_text()
    reader = threading.Thread(target=lambda: reports.extend(proc.stdout), daemon=True)
    proc.latest = lambda: json.loads(reports[-1])["peers"] if reports else []
    reader.start()
    try:
        yield proc
    finally:
        proc.kill()
        proc.wait()
        reader.join()


def connected(node, peer, outbound):
    """The Go node's record of our node, or None."""
    for p in node.peers():
        if p["node_info"]["id"] == peer:
            assert p["is_outbound"] == outbound, p
            return p


def main(seconds):
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        dialed, dialer = tmp / "dialed", tmp / "dialer"
        dialed.mkdir(), dialer.mkdir()
        # The first probe listens and the Go node dials it. The second dials.
        port = ports(1)[0]
        id = run_id(dialed)
        with go_node(
            tmp / "go", {"persistent_peers": f"{id}@127.0.0.1:{port}"}, height=2
        ) as go, probe(dialed, f"--p2p-laddr=127.0.0.1:{port}") as a, probe(
            dialer, f"--persistent-peers={go.address}"
        ) as b:
            b_id = b.address.split("@")[0]
            wait("Go to dial us", lambda: connected(go, id, True), 90)
            wait("Go to accept us", lambda: connected(go, b_id, False))
            # Each probe learns the other's address only from the Go node.
            for home, other in ((dialed, b_id), (dialer, id)):
                wait("address exchange", lambda: knows(a if home == dialed else b, other), 60)
            start, height = monotonic(), go.height()
            durations = {id: 0, b_id: 0}
            while monotonic() - start < seconds:
                for peer, outbound in ((id, True), (b_id, False)):
                    record = connected(go, peer, outbound)
                    assert record, f"Go lost {peer} after {monotonic() - start:.0f} s"
                    age = int(record["connection_status"]["Duration"]) / 1e9
                    assert age > durations[peer], f"{peer} reconnected"
                    durations[peer] = age
                assert a.poll() is None and b.poll() is None
                sleep(2)
            for p in go.peers():
                status = p["connection_status"]
                print(
                    p["node_info"]["moniker"], p["node_info"]["id"],
                    "outbound" if p["is_outbound"] else "inbound",
                    f"{int(status['Duration']) / 1e9:.0f} s",
                    "sent", status["SendMonitor"]["Bytes"],
                    "received", status["RecvMonitor"]["Bytes"],
                )
            print(f"Go went from height {height} to {go.height()}")


def run_id(home):
    result = subprocess.run(
        [BIN, "node-id", str(home / "config/node_key.json")],
        capture_output=True, text=True, check=True,
    )
    return result.stdout.strip()


def knows(probe, id):
    return any(p["node_info"]["id"] == id for p in probe.latest())


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 30)
