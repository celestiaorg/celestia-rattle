"""Compare Cosmos math with the same Go corpus used by celestia-rs."""

import json
import os
from pathlib import Path
from subprocess import check_output
from protocol import HERE, frame, frames, msg


def check(cases):
    data = b"".join(
        frame(
            msg(1, c["op"].encode())
            + b"".join(msg(2, arg.encode()) for arg in c["args"])
        )
        for c in cases
    )
    actual = frames(check_output([HERE.parent / "celestia", "sdk-math"], input=data))
    failures = []
    for case, got in zip(cases, actual, strict=True):
        want = case["out"]
        if want in ("error", "panic"):
            want = "error"
        if want == "nil":
            want = "0.000000000000000000" if case["op"].startswith("dec_") else "0"
        if got.decode() != want:
            failures.append((case, got))
    print(len(cases), "vectors", len(failures), "mismatches")
    assert not failures, failures[:8]


if __name__ == "__main__":
    root = Path(os.environ.get("CELESTIA_RS", HERE.parent.parent / "celestia-rs"))
    check(
        json.loads((root / "conformance/fixtures/math/vectors.json").read_bytes())[
            "vectors"
        ]
    )
