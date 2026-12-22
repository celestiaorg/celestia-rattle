"""Replay CometBFT query and info bodies from the Go RPC differential corpus."""

import gzip
import json
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from commit_vectors import exe, root
from protocol import frame, frames
from rpc_chain import fixture


def http_cases(name, methods=None):
    doc = json.loads(
        gzip.decompress(
            (root.parent / "rpccorpus" / name / "corpus.json.gz").read_bytes()
        )
    )
    methods = methods or {"health", "abci_info", "abci_query"}
    for item in doc["entries"]:
        if item["kind"] != "http":
            continue
        if item["method"] == "GET":
            raw = item["path"]
            if raw[1:].split("?")[0] not in methods:
                continue
        elif item["method"] == "POST" and item["path"] == "/":
            raw = item.get("body", "")
            try:
                call = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(call, dict) or call.get("method") not in methods:
                continue
        else:
            continue
        yield (
            raw.encode(),
            item.get("resp", "").encode(),
            item["status"],
            item.get("content_type"),
        )


def cases(name):
    for req, res, _, _ in http_cases(name):
        yield req, res


def compare(name, journal):
    tests = list(cases(name))
    raw = b"".join(frame(req) for req, _ in tests)
    results = check_output([exe, "rpc", journal], input=raw)
    errors = []
    for (req, want), got in zip(tests, frames(results), strict=True):
        if got != want:
            i = next(
                (n for n, (x, y) in enumerate(zip(want, got)) if x != y),
                min(len(want), len(got)),
            )
            errors.append((req[:82], i, want[i : i + 70], got[i : i + 70]))
    assert not errors, (len(errors), errors[:5])
    print(name, len(tests), "RPC replies matched")


def main():
    with TemporaryDirectory() as tmp:
        for name in ("staking", "ibc", "blob"):
            db = check_output([exe, "import-blocks"], input=b"".join(fixture(name)))
            path = Path(tmp) / name
            path.write_bytes(list(frames(db))[2])
            compare(name, path)


if __name__ == "__main__":
    main()
