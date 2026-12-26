"""Compare both Ed25519 rules of Go nodes: ZIP-215 and the Go standard library.

Consensus and IBC accept every ZIP-215 signature. Fibre settlement calls
crypto/ed25519 directly, which is cofactorless and compares R as bytes.
"""

import json
import subprocess

from commit_vectors import exe
from protocol import HERE, frame

if __name__ == "__main__":
    rows = json.loads((HERE / "fixtures/ed25519-rules.json").read_text())["rows"]
    raw = b"".join(frame(bytes.fromhex(x)) for row in rows for x in row[:3])
    out = subprocess.check_output([exe, "verify-ed25519"], input=raw).decode().split()
    want = [f"{int(row[3])}{int(row[4])}" for row in rows]
    assert out == want, [(i, a, b) for i, (a, b) in enumerate(zip(out, want)) if a != b]
    print(len(rows), "Ed25519 cases matched", {w: want.count(w) for w in sorted(set(want))})
