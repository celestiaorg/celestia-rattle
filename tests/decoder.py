"""Compare acceptance and untruncated wire errors with celestia-rs."""
import json
import os
from pathlib import Path
import subprocess

from protocol import frame, frames
from signed_check import TARGET


# Go prints the interface of messages in full, celestia-rs only its name.
INTERFACE = b"*interface { ProtoMessage(); Reset(); String() string }"


def check():
    root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs"))
    cases = json.loads((root / "conformance/fixtures/txdecode/vectors.json").read_text())["vectors"]
    stream = b"".join(frame(bytes.fromhex(item["tx"])) for item in cases)
    expected = frames(subprocess.check_output([TARGET / "decoder_oracle"], input=stream))
    actual = frames(subprocess.check_output([TARGET / "celestia-signed", "tx-wire"], input=stream))
    accepted = 0
    for case, ref, result in zip(cases, expected, actual, strict=True):
        assert result.replace(INTERFACE, b"*types.Msg") == ref, (case["name"], result[:200], ref[:200])
        accepted += not result
    print(len(cases), "matching outcomes including", accepted, "accepted transactions")


if __name__ == "__main__":
    check()
