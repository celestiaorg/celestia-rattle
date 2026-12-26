"""Compare signed ABCI histories with replies recorded from Go celestia-app.

Each fixture holds the replies of one binary (v9.0.8, v10.6.0 or v11.0.3) to
the requests that the test builds. To record again, point GO_ORACLES at a
directory with programs go-v9, go-v10 and go-v11. Each one reads framed ABCI
requests on stdin, calls app.New(...) and writes framed ABCI responses.
"""

import hashlib
import json
import os
import re
from pathlib import Path
import subprocess

from commit_vectors import exe
from protocol import HERE, fields, frame, frames, msg, num

RECORDS = HERE / "fixtures/go"


def join(items):
    return b"".join(msg(k, v) if isinstance(v, bytes) else num(k, v) for k, v in items)


def text(log):
    """Drop what BaseApp adds to a recovered panic, such as its trace."""
    log = log.decode(errors="replace").split("\nstack:")[0]
    # These depend on how the Go program was built.
    log = re.sub(r" \[/[^ ]*\.go:\d+\]", "", log).replace("\xa0", " ")
    log = log.split("\ncaused by transaction:")[0]
    if log.startswith("recovered: "):
        log = log[11:].removesuffix(": panic")
    if len(log) > 10000:
        log = log[:100] + hashlib.sha256(log.encode()).hexdigest()
    return log


def summary(raw):
    """Reduce a reply to its transaction outcomes and a digest without logs."""
    kind, body = next(fields(raw))
    if kind == 1:
        return {"exception": dict(fields(body))[1].decode(errors="replace").split("\n")[0]}
    if kind in (9, 7):
        d = dict(fields(body))
        row = {"code": d.get(1, 0), "log": text(d.get(3, b""))}
        if kind == 7 and 7 in d:
            row["value"] = hashlib.sha256(d[7]).hexdigest()
        return row
    if kind == 18:
        return {"accepted": dict(fields(body)) == {1: 1}}
    if kind != 21:
        return {"digest": hashlib.sha256(raw).hexdigest()}
    results = []
    kept = []
    for k, v in fields(body):
        if k == 2:
            d = dict(fields(v))
            log = text(d.get(3, b""))
            space = d.get(8, b"").decode()
            results.append([d.get(1, 0), space, d.get(6, 0), log])
            v = join((i, x) for i, x in fields(v) if i != 3)
        kept.append((k, v))
    return {
        "results": results,
        "app_hash": dict(fields(body))[5].hex(),
        "digest": hashlib.sha256(join(kept)).hexdigest(),
    }


def check(name, version, requests, logs=True):
    """Return the recorded outcomes after the port has matched them.

    Without logs, a failed transaction needs only the code of Go. With "state",
    the gas and the app hash must match too, but not the texts in the events.
    """
    raw = b"".join(map(frame, requests))
    path = RECORDS / f"{name}-v{version}.json"
    if folder := os.getenv("GO_ORACLES"):
        out = subprocess.check_output([Path(folder) / f"go-v{version}"], input=raw)
        rows = [summary(r) for r in frames(out)]
        data = {"input": hashlib.sha256(raw).hexdigest(), "replies": rows}
        path.parent.mkdir(exist_ok=True)
        text = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows)
        path.write_text(f'{{"input":"{data["input"]}","replies":[\n{text}\n]}}\n')
    recorded = json.loads(path.read_text())
    # A changed scenario needs a new recording.
    assert hashlib.sha256(raw).hexdigest() == recorded["input"], name
    want = recorded["replies"]
    assert len(want) == len(requests)
    got = [summary(r) for r in frames(subprocess.check_output([exe, "abci-signed"], input=raw))]
    failures = []
    for i, (x, y) in enumerate(zip(want, got, strict=True)):
        if "value" not in x:
            y.pop("value", None)  # An older recording.
        elif x["value"] != y.get("value"):
            failures.append((i, "value", str(x)[:300], str(y)[:300]))
        if x == y or (not logs and ("exception" in x and "exception" in y)):
            continue
        if not logs and "code" in x and x["code"] == y.get("code"):
            continue
        if "results" not in x or "results" not in y:
            failures.append((i, str(x)[:300], str(y)[:300]))
            continue
        for n, (p, q) in enumerate(zip(x["results"], y["results"], strict=True)):
            if (p if logs is True else p[:3]) != (q if logs is True else q[:3]):
                failures.append((i, n, p, q))
        for key in ("app_hash", "digest"):
            if x[key] != y[key] and not (key == "digest" and logs == "state"):
                failures.append((i, key))
    codes = [[r[0] for r in x["results"]] for x in want if "results" in x]
    print(f"{name} v{version}", sum(codes, []), "exceptions:", sum("exception" in x for x in want))
    assert not failures, "\n".join(map(str, failures[:12]))
    return want
