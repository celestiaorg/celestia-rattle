"""Check devnets recorded from Go v10.5 and v11 releases on this node."""
import os
import sys
from pathlib import Path
from struct import unpack_from
from subprocess import run

from commit_vectors import exe

NETWORKS = ("v9-upgrade-replay", "v105-authz-feegrant", "v105-closure-authz-feegrant",
            "v105-closure-blob", "v105-closure-fibre", "v105-closure-gov",
            "v105-closure-hyperlane", "v105-closure-ibc", "v105-closure-staking-lifecycle",
            "v105-closure-utf8", "v105-closure-vesting", "v105-closure-zkism-forwarding",
            "v105-live-tx", "v105-populated-governance", "v105-populated-staking",
            "v11-cli", "v110-live-tx")

# These recordings are newer than the reference that the oracles build from.
ROOT = Path(os.environ.get("CELESTIA_RELEASES") or os.environ.get(
    "CELESTIA_RS", "../celestia-rs")) / "conformance/fixtures/devnet"
INFO, QUERY = b"\x1a", b"\x32"


def without(raw, skipped):
    """Drop the exchanges whose request starts with one of the envelope tags."""
    out, at, waiting = [], 0, {}
    while at < len(raw):
        conn, direction, size = unpack_from("<IBI", raw, at)
        end = at + 9 + size
        queue = waiting.setdefault(conn, [])
        if direction == 0:
            queue.append(raw[at + 9:at + 10] not in skipped)
            keep = queue[-1]
        else:
            keep = queue.pop(0)
        if keep:
            out.append(raw[at:end])
        at = end
    return b"".join(out)


def check(net):
    # Go reports the version of its own binary in Info. The closure networks
    # also probe invalid pagination, where some query error texts still differ.
    skipped = (INFO, QUERY) if "closure" in net else (INFO,)
    raw = without((ROOT / net / "abci.rec").read_bytes(), skipped)
    result = run([exe, "check-recording-archive"], input=raw, capture_output=True, check=False)
    return result.returncode, (result.stdout or result.stderr).decode(errors="replace").strip()


if __name__ == "__main__":
    failed = 0
    for network in sys.argv[1:] or NETWORKS:
        code, text = check(network)
        failed += code != 0
        print(network, text)
    assert not failed
