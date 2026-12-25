"""Replay the v10 devnet through the tagged v11 upgrade and compare every reply."""
from struct import unpack_from
from subprocess import run

from commit_vectors import exe
from standalone import ROOT
HALT = b'UPGRADE "v11" NEEDED at height: 100: '


def before_halt(raw):
    """Drop the requests that the v10 binary refused at the upgrade height."""
    records, at, commit = [], 0, 0
    while at < len(raw):
        conn, direction, size = unpack_from("<IBI", raw, at)
        records.append((conn, direction, raw[at:at + 9 + size]))
        at += 9 + size
        # A Commit response is field 12 of the ABCI Response envelope.
        if direction == 1 and records[-1][2][9:10] == b"\x62":
            commit = len(records)
    assert any(HALT in data for _, _, data in records[commit:])
    kept = records[:commit]
    # Another connection can have a request in flight at the last commit.
    for conn in {c for c, _, _ in kept}:
        while sum(1 - 2 * d for c, d, _ in kept if c == conn) > 0:
            last = max(i for i, (c, d, _) in enumerate(kept) if (c, d) == (conn, 0))
            del kept[last]
    return b"".join(data for _, _, data in kept)


if __name__ == "__main__":
    raw = before_halt((ROOT / "upgrade/abci.rec").read_bytes())
    raw += (ROOT / "upgrade/v11-tagged-upgrade/abci.rec").read_bytes()
    checked = run([exe, "check-recording"], input=raw, capture_output=True, check=False)
    assert checked.returncode == 0, checked.stderr
    result = checked.stdout.decode()
    assert result.endswith("matched at height 100\n"), result
    print("v11 upgrade", result.strip())
