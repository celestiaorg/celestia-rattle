"""Deliver the full wire corpus, including duplicates and malformed SDK messages."""

import json
import os
from pathlib import Path
from finalize_ante import run

if __name__ == "__main__":
    root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs"))
    fixture = root / "conformance/fixtures/txdecode/vectors.json"
    rows = [
        (bytes.fromhex(v["tx"]), v["name"])
        for v in json.loads(fixture.read_text())["vectors"]
    ]
    for net in ("empty", "v9-empty"):
        run(net, rows)
