"""Exercise Go consensus WAL vectors distributed with celestia-rs."""
from hashlib import sha256
from pathlib import Path
import json
import os
from subprocess import check_output
from protocol import frame, fields

root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs"))
vectors = json.loads((root / "conformance/fixtures/consensus/wal.json").read_text())


def call(*args, data):
    return check_output(["./celestia", *args], input=data)


for case in vectors["cases"]:
    files = {k: bytes.fromhex(v) for k,v in case.get("files", vectors["files"]).items()}
    if case["name"] == "fresh_head":
        files[f"wal.{len(files)-1:03}"] = files["wal"]
        files["wal"] = b""
    for change in case.get("mutations", []):
        name = change["file"]
        buf = bytearray(files[name])
        value = bytes.fromhex(change["value"])
        if change["kind"] == "append":
            buf.extend(value)
        elif change["kind"] == "xor":
            buf[change["offset"]] ^= value[0]
        else:
            assert change["kind"] == "truncate"
            del buf[-change["count"]:]
        files[name] = bytes(buf)
    segments = [files[k] for k in sorted(files) if k != "wal"] + [files["wal"]]
    payload = b"".join(map(frame, segments))
    if case["name"] == "clean":
        stream = b"".join(segments)
        cursor = 0
        messages = []
        while cursor < len(stream):
            size = int.from_bytes(stream[cursor+4:cursor+8], "big")
            messages.append(frame(stream[cursor+8:cursor+8+size]))
            cursor += 8 + size
        assert call("wal-encode", data=b"".join(messages)) == stream
        assert call("wal-prefix", data=stream+b"\0"*7) == stream
        assert call("wal-prefix", data=stream[:-1]) == stream[:-size-8]
        payload = frame(stream[:17]) + frame(stream[17:])
    for expected in case["searches"]:
        raw = call("wal-search", str(expected["height"]), str(case.get("total_size_limit",0)), data=payload)
        result = dict(fields(raw))
        assert result.get(4,0) == case["info"]["min_index"]
        assert result[5] == case["info"]["total_size"]
        records = result.get(2,b"")
        cursor = count = 0
        while cursor < len(records):
            cursor += 8 + int.from_bytes(records[cursor+4:cursor+8], "big")
            count += 1
        got = dict(height=expected["height"], found=bool(result.get(1)), count=count,
                   sha256=sha256(records).hexdigest(), err=result.get(3,b"").decode())
        assert got == expected, (case["name"], got, expected)
    print(case["name"], len(case["searches"]), "searches")
