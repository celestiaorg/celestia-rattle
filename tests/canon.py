"""Unusual encodings of blocks, commits, evidence and packets, as Go reads them.

The fixture comes from tests/canon_oracle.go. Set CELESTIA_APP to a source tree
of celestia-app to build that program and compare more encodings.
"""

import os
import re
from pathlib import Path
from subprocess import check_output, run
from tempfile import TemporaryDirectory

from commit_vectors import exe
from protocol import fields, frame, frames, msg, num

KINDS = ["commit", "evlist", "block", "message"]
here = Path(__file__).parent


def check(text):
    rows = [line.split(" ") for line in text.splitlines()]
    raw = b"".join(
        frame(num(1, KINDS.index(kind) + 1) + msg(2, bytes.fromhex(data[:-1])))
        for kind, data, _ in rows
    )
    replies = check_output([exe, "bft", "canon"], input=raw)
    for (kind, data, want), reply in zip(rows, frames(replies), strict=True):
        reply = dict(fields(reply))
        got = reply[1].hex() if 1 in reply else "-"
        assert got == want, (kind, data, got, want, reply.get(2))
    return len(rows)


def generate(app, rounds):
    app = Path(app)
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        mod = re.sub(r"(?m)^module .*", "module vectors", (app / "go.mod").read_text())
        (tmp / "go.mod").write_text(mod)
        (tmp / "go.sum").write_text((app / "go.sum").read_text())
        source = (here / "canon_oracle.go").read_text()
        (tmp / "main.go").write_text(source.replace("//go:build ignore\n", ""))
        env = {**os.environ, "GOFLAGS": "-mod=mod"}
        run(["go", "build", "-o", "vectors", "."], cwd=tmp, env=env, check=True)
        for seed in range(rounds):
            yield check_output([tmp / "vectors", str(seed), "10000"], text=True)


if __name__ == "__main__":
    print(check((here / "fixtures/go-encodings.txt").read_text()), "Go encodings matched")
    if app := os.environ.get("CELESTIA_APP"):
        print(sum(map(check, generate(app, 5))), "generated encodings matched")
