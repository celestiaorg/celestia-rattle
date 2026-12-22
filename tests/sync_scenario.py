"""Create a synthetic height-one IBC state and restore it in both ABCI servers."""

import os
import tempfile
from snapshots import serve, snapshot, zlib, subprocess, TARGET
from protocol import frame, frames, fields, msg, num


def nodes(items, out):
    if len(items) == 1:
        k, v = items[0]
        out.append(msg(2, msg(1, k) + msg(2, v) + num(3, 1)))
        return 0
    mid = len(items) // 2
    height = 1 + max(nodes(items[:mid], out), nodes(items[mid:], out))
    out.append(msg(2, msg(1, items[mid][0]) + num(3, 1) + num(4, height)))
    return height


def seed(chain, prefix, records, version):
    records = dict(records)
    q = msg(14, num(1, 1) + num(2, 3))
    exported = serve(chain, prefix + [msg(12), q])
    chunk = dict(fields(next(fields(exported[-1]))[1]))[1]
    names = []
    grouped = {}
    for item in frames(zlib.decompress(chunk)):
        k, v = next(fields(item))
        obj = dict(fields(v))
        if k == 1:
            name = obj[1].decode()
            names.append(name)
            grouped[name] = [item]
        elif name == "ibc":
            if not obj.get(4):
                records.setdefault(obj[1], obj.get(2, b""))
        else:
            grouped[name].append(item)
    nodes(sorted(records.items()), grouped["ibc"])
    raw = b"".join(frame(item) for name in names for item in grouped[name])
    checked = subprocess.check_output(
        [TARGET / "snapshot_oracle", "1", *names], input=raw
    )
    chunk = zlib.compress(checked[32:])
    return [
        msg(13, msg(1, snapshot(1, [chunk])) + msg(2, checked[:32]) + num(3, version)),
        msg(15, msg(2, chunk)),
    ]


def reference(chain, requests):
    with tempfile.TemporaryDirectory() as home:
        output = subprocess.check_output(
            [TARGET / "oracle", "--sync-chain=" + chain.decode()],
            input=b"".join(map(frame, requests)),
            env=dict(os.environ, ORACLE_SNAPSHOT_HOME=home),
        )
    it = frames(output)
    return [r for q, r, d in zip(it, it, it)]
