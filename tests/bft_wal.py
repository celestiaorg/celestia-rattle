"""The file WAL of the consensus core on the Go vectors, and its limits."""

import json
import os
import tempfile
from hashlib import sha256
from pathlib import Path
from subprocess import check_output, run

from commit_vectors import exe
from protocol import fields, frame, msg, num

root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs"))
vectors = json.loads((root / "conformance/fixtures/consensus/wal.json").read_text())


def call(*args, data=b""):
    return check_output([exe, "bft", *map(str, args)], input=data)


def search(path, height, limit=0):
    return dict(fields(call("wal-search", path, height, limit)))


def records(raw):
    out = []
    while raw:
        size = 8 + int.from_bytes(raw[4:8], "big")
        out.append(raw[8:size])
        raw = raw[size:]
    return out


def group(path):
    return {p.name: p.read_bytes() for p in Path(path).iterdir()}


def end(height):
    return msg(1, num(1, 1712000000)) + msg(2, msg(4, num(1, height)))


def go_vectors(path):
    total = 0
    for case in vectors["cases"]:
        here = path / case["name"]
        here.mkdir()
        files = {
            k: bytes.fromhex(v) for k, v in case.get("files", vectors["files"]).items()
        }
        if case["name"] == "fresh_head":
            files[f"wal.{len(files) - 1:03}"] = files["wal"]
            files["wal"] = b""
        for change in case.get("mutations", []):
            data = bytearray(files[change["file"]])
            value = bytes.fromhex(change["value"])
            if change["kind"] == "append":
                data.extend(value)
            elif change["kind"] == "xor":
                data[change["offset"]] ^= value[0]
            else:
                del data[-change["count"] :]
            files[change["file"]] = bytes(data)
        for name, data in files.items():
            (here / name).write_bytes(data)
        for expected in case["searches"]:
            got = search(here / "wal", expected["height"], case.get("total_size_limit", 0))
            assert got.get(4, 0) == case["info"]["min_index"]
            assert got[5] == case["info"]["total_size"]
            # The command encodes the decoded records again, so this also
            # compares the encoding with Go.
            found = got.get(2, b"")
            error = got.get(3, b"").decode()
            result = {
                "height": expected["height"],
                "found": bool(got.get(1)),
                "count": len(records(found)),
                "sha256": sha256(found).hexdigest(),
                "err": error,
            }
            assert result == expected, (case["name"], result, expected)
            total += 1
    print(total, "Go searches matched")


def limits(path):
    heights = b"".join(frame(end(h)) for h in range(1, 400))
    call("wal-write", path / "wal", 200, 1000, data=heights)
    files = group(path)
    assert files.keys() > {"wal"}
    assert all(len(v) < 250 for v in files.values())
    assert sum(map(len, files.values())) < 1200
    kept = [r for k in sorted(files, key=lambda k: k if k != "wal" else "x") for r in records(files[k])]
    assert kept == [end(h) for h in range(400 - len(kept), 400)]
    assert search(path / "wal", 399)[1] == 1
    assert 1 not in search(path / "wal", 1)
    # A stop between the rename and the new head leaves no head. The markers
    # of the older files must stay visible.
    (path / "wal").rename(path / f"wal.{max(int(k[4:]) for k in files if k != 'wal') + 1:03}")
    assert search(path / "wal", 399)[1] == 1
    assert (path / "wal").read_bytes() == b""
    assert oct((path / "wal").stat().st_mode & 0o777) == "0o600"
    print("rotation and pruning passed")


def repair(path):
    call("wal-write", path / "wal", 0, 0, data=b"".join(frame(end(h)) for h in range(1, 9)))
    whole = (path / "wal").read_bytes()
    size = len(whole) // 9 + 1
    for cut in range(1, 2 * size):
        (path / "wal").write_bytes(whole[:-cut])
        call("wal-repair", path / "wal")
        got = (path / "wal").read_bytes()
        assert whole.startswith(got) and len(whole) - cut - len(got) < size
        records(got)
        assert dict(fields(call("wal-search", path / "wal", 5, 0))).get(3) is None
        if got != whole[:-cut]:
            assert (path / "wal.CORRUPTED").read_bytes() == whole[:-cut]
    # Nothing readable is left, so the log starts again.
    (path / "wal").write_bytes(b"\xff" * 50)
    call("wal-repair", path / "wal")
    assert search(path / "wal", 0)[1] == 1
    print("truncated tails repaired")


def refuse(path):
    for bad in (b"", b"\x0a\x00", msg(1) + msg(2, msg(2, msg(1, b""))), b"\xff"):
        reply = run([exe, "bft", "wal-write", path / "wal", "0", "0"], input=frame(bad), capture_output=True)
        assert reply.returncode == 2, bad
    print("malformed records refused")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as name:
        for i, check in enumerate((go_vectors, limits, repair, refuse)):
            here = Path(name) / str(i)
            here.mkdir()
            check(here)
