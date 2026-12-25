"""Replay the v10 devnet through the tagged v11 upgrade and compare every reply."""
from subprocess import run

from commit_vectors import exe
from protocol import HERE
from signed_replay import recorded

if __name__ == "__main__":
    raw = recorded("upgrade")
    raw += (HERE / "fixtures/v11-upgrade.rec").read_bytes()
    checked = run([exe, "check-recording"], input=raw, capture_output=True, check=False)
    assert checked.returncode == 0, checked.stderr
    result = checked.stdout.decode()
    assert result.endswith("matched at height 100\n"), result
    print("v11 upgrade", result.strip())
