"""Check recorded celestia-app responses directly with a fresh Rattle state machine."""

import json
from subprocess import run as invoke

from commit_vectors import exe
from signed_replay import ROOT, recorded
from standalone import NETWORKS


def run(net):
    mode = "check-recording"
    if net in ("ibc", "v9-ibc", "ibc-edge", "ibc-upgrades"):
        mode = "check-recording-ibc-fixture"
    path = ROOT / net
    height = json.loads((path / "meta.json").read_text())["committed_heights"]
    options = ["--go-text"] if net == "ibc-upgrades" else []
    raw = recorded(net)
    if options:
        strict = invoke([exe, mode], input=raw, capture_output=True, check=False)
        assert strict.returncode == 2 and b"exchange 261 " in strict.stderr
    checked = invoke([exe, mode, *options], input=raw, capture_output=True, check=False)
    assert checked.returncode == 0, checked.stderr
    exceptions = [261, 481, 487, 501] if options else []
    # A slow machine also gets warnings about the time of a step.
    lines = checked.stderr.splitlines(keepends=True)
    notes = b"".join(line for line in lines if not line.startswith(b"slow:"))
    assert notes == b"".join(
        f"exchange {i} matched after Go diagnostic text normalization\n".encode()
        for i in exceptions
    )
    result = checked.stdout.decode()
    assert result.endswith(f"matched at height {height}\n"), result
    print(net, result.strip())
    return int(result.split()[0])


if __name__ == "__main__":
    total = sum(run(net) for net in NETWORKS)
    assert total == 25497
    print(total, "exchanges matched, including four normalized Go diagnostics")
