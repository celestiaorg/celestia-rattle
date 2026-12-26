"""Deliver the full wire corpus, including duplicates and malformed SDK messages."""

import json
import os
from pathlib import Path
from finalize_ante import run

# Go names both kinds of clients in the error of these, celestia-rs does not.
KINDS = "random-valid/491", "random-valid/multi/70"
KIND_TEXT = b"client-type does not match client. expected: 09-localhost, got: "


def vectors():
    root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs"))
    fixture = root / "conformance/fixtures/txdecode/vectors.json"
    return [
        (bytes.fromhex(v["tx"]), v["name"])
        for v in json.loads(fixture.read_text())["vectors"]
    ]


if __name__ == "__main__":
    rows = vectors()
    for net in ("empty", "v9-empty"):
        run(net, rows, KINDS, KIND_TEXT)
