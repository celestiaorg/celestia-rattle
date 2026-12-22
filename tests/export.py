"""Compare committed application exports with the Rust export_app_state API."""

import subprocess
import sys

from commit_vectors import exe
from protocol import fields, frame, frames
from signed_redelegation import history
from signed_replay import ROOT


def decode(raw):
    it = frames(raw)
    obj = {k: next(it) for k in ("height", "validators", "consensus")}
    for k, v in zip(it, it, strict=True):
        obj[k.decode()] = v
    return obj


def run(net):
    req = history(net)
    if next(fields(req[-1]))[0] != 11:
        req.pop()
    check(net, req)


def check(net, req):
    data = b"".join(map(frame, req))
    rust = subprocess.run(
        ["target/oracle", "--export"], input=data, check=False, capture_output=True
    )
    app = subprocess.run([exe, "export"], input=data, check=False, capture_output=True)
    if rust.returncode:
        assert (
            app.returncode == rust.returncode == 2
            and not app.stdout
            and net.startswith("v9")
        ), (net, app.stderr, rust.stderr)
        assert all(b"unknown store fibre" in r.stderr for r in (app, rust)), (
            net,
            app.stderr,
            rust.stderr,
        )
        print(net, "unavailable Fibre store", flush=True)
        return
    assert not app.returncode, (net, app.stderr)
    want = decode(rust.stdout)
    got = decode(app.stdout)
    assert len(got) == 30
    if net in ("empty", "staking", "fibre", "ibc"):
        genesis = b"".join(map(frame, req[:3]))
        early = decode(
            subprocess.check_output(["target/oracle", "--export"], input=genesis)
        )
        historical = decode(subprocess.check_output([exe, "export", "1"], input=data))
        for name, value in historical.items():
            assert value == early[name], (net, 1, name)

    for k, b in got.items():
        a = want[k]
        if a != b:
            pos = next(
                (i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b))
            )
            raise AssertionError(
                (net, k, len(a), len(b), pos, a[pos : pos + 38], b[pos : pos + 38])
            )
    assert rust.stdout == app.stdout, net
    print(net, len(got), want["height"].decode(), flush=True)


if __name__ == "__main__":
    for n in sys.argv[1:] or sorted(p.parent.name for p in ROOT.glob("*/abci.rec")):
        run(n)
