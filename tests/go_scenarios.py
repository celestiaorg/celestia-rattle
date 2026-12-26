"""Replay the scenarios of other tests against replies recorded from Go.

Those tests compare with celestia-rs, which has differences from Go of its own.
These recordings also hold the error texts: a failed proposal stores its text
in state, so that a different one forks the chain.

Set GO_ORACLES as go_vectors.py describes to record again.
"""

import base64
import contextlib
import io
import json
import os
import random
import re
import runpy
import subprocess
import sys
from pathlib import Path

import go_vectors
import signed_scenario
from commit_vectors import exe
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from protocol import HERE, fields, frame, frames, msg


def outcome(raw):
    s = go_vectors.summary(raw)
    if b"proto:\xc2\xa0" in raw:
        # The spacing of these errors, here in events, depends on the Go binary.
        s.pop("digest", None)
    if "results" in s:
        # Go names the source line of some errors.
        for r in s["results"]:
            r[3] = re.sub(r" \[[^\] ]*\.go:\d+\]", "", r[3])
    elif "code" in s:
        s = {"code": s["code"]}
    elif "exception" in s:
        s = {"exception": True}
    return s


def genesis(request):
    """Go reads this hash as hexadecimal text, celestia-rs also as base64."""

    def change(found):
        value = base64.b64decode(found[2]).hex().upper().encode()
        return found[1] + value + b'"'

    kind, body = next(fields(request))
    if kind != 5:
        return request
    old = dict(fields(body))[5]
    new = re.sub(rb'("next_validators_hash": ?")([^"]{44})"', change, old)
    return msg(5, go_vectors.join((k, new if k == 5 else v) for k, v in fields(body)))


def replies(command, raw):
    out = subprocess.run(command, input=raw, stdout=subprocess.PIPE, check=False)
    return [outcome(r) for r in frames(out.stdout)]


def replay(name):
    """Run one test script with fixed keys and return its request histories."""
    seen = []
    rand = random.Random(name)
    real = signed_scenario.compare, ec.generate_private_key, os.urandom
    generate = ed25519.Ed25519PrivateKey.generate

    def check(_, version, requests, logs=True):
        raw = b"".join(frame(genesis(r)) for r in requests)
        seen.append((version, raw))
        out = subprocess.check_output([exe, "abci-signed"], input=raw)
        return [(q, r, b"") for q, r in zip(requests, frames(out), strict=True)]

    def compare(net, scenario, *args, **kwargs):
        replies = []
        for version in (9,) if net.startswith("v9-") else (10, 11):
            kwargs.update(recorded=name, version=version)
            replies.append(real[0](net, scenario, *args, **kwargs))
        # The scripts expect the results of celestia-rs, which runs v10 here.
        return replies[0]

    ec.generate_private_key = lambda curve, *_: ec.derive_private_key(
        rand.getrandbits(248) + 1, curve
    )
    ed25519.Ed25519PrivateKey.generate = lambda: (
        ed25519.Ed25519PrivateKey.from_private_bytes(rand.randbytes(32))
    )
    os.urandom = rand.randbytes
    checked, go_vectors.check = go_vectors.check, check
    signed_scenario.compare = compare
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(HERE / f"{name}.py"), run_name="__main__")
    finally:
        go_vectors.check = checked
        signed_scenario.compare, ec.generate_private_key, os.urandom = real
        ed25519.Ed25519PrivateKey.generate = generate
    return seen


def run(name):
    path = go_vectors.RECORDS / f"scenarios/{name}.json"
    histories = replay(name)
    if folder := os.getenv("GO_ORACLES"):
        rows = [
            json.dumps(replies([Path(folder) / f"go-v{v}"], raw), separators=(",", ":"))
            for v, raw in histories
        ]
        path.parent.mkdir(exist_ok=True)
        path.write_text("[\n" + ",\n".join(rows) + "\n]\n")
    failures = []
    recorded = json.loads(path.read_text())
    for i, ((version, raw), want) in enumerate(zip(histories, recorded, strict=True)):
        got = replies([exe, "abci-signed"], raw)
        for n, (x, y) in enumerate(zip(want, got, strict=True)):
            for key in x:
                if x[key] == y.get(key):
                    continue
                pair = x[key], y.get(key)
                if key == "results" and pair[1]:
                    pair = next(p for p in zip(*pair) if p[0] != p[1])
                failures.append(f"history {i} v{version} reply {n} {key} {pair}"[:900])
    print(name, len(histories), "histories")
    assert not failures, "\n".join(failures[:6])


if __name__ == "__main__":
    if len(sys.argv) == 2:
        run(sys.argv[1])
    # Some modules make keys when they are imported, so use new processes.
    names = signed_scenario.RECORDED if len(sys.argv) == 1 else sys.argv[1:]
    for name in names if len(sys.argv) != 2 else []:
        subprocess.run([sys.executable, __file__, name], check=True)
