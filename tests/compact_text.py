"""Compare protobuf error text across the SDK message registry."""

import json
import os
from pathlib import Path
from subprocess import check_output
from protocol import HERE, frame, frames, num, msg
from commit_vectors import exe

# What CompactTextString of gogoproto v1.7.2 writes where celestia-rs differs.
GO = json.loads((HERE / "fixtures/go/compact-text.json").read_text())

REFERENCE = Path(os.getenv("CELESTIA_RS", "../celestia-rs"))
schema = json.loads(
    (REFERENCE / "conformance/fixtures/txdecode/registry.json").read_text()
)
types = {m["name"]: m for m in schema["messages"]}


def sample(name, depth=0):
    result = b""
    for field in types[name]["fields"]:
        tag = field["number"]
        kind = field["type"]
        if kind == 11:
            child = field["type_name"][1:]
            payload = sample(child, depth + 1) if depth < 2 else b""
            result += msg(tag, payload)
        elif kind in (9, 12):
            payload = b"123" if kind == 9 else b'\t\r\n\x00\xff"\\'
            result += msg(tag, payload)
        elif field["repeated"]:
            result += msg(tag, b"\0\1\x07") + num(tag, 9)
        else:
            result += num(tag, 1 if kind == 14 else (1 << 64) - 2)
    return result


def run(version):
    cases = []
    for name, m in types.items():
        url = ("/" + name).encode()
        cases.extend([(url, b""), (url, sample(name))])
        for f in m["fields"]:
            tag = f["number"]
            if f["type"] in (9, 12):
                for v in [b"", b"0x" + b"CA" * 32, b"012", b"\n\x00\x7f\xff"]:
                    cases.append((url, msg(tag, v)))
            elif f["type"] == 11:
                cases.append((url, msg(tag, b"")))
            else:
                cases.append((url, num(tag, 1)))
    extra = (
        num(7, 198)
        + msg(8, b"\n\xff\x00")
        + bytes([73])
        + b"abcdefgh"
        + bytes([85])
        + b"ijkl"
    )
    cases.extend(
        [
            (b"/google.protobuf.Any", extra),
            (b"/cosmos.gov.v1.MsgSubmitProposal", msg(1, extra)),
        ]
    )
    raw = b"".join(frame(u) + frame(v) for u, v in cases)
    ref = list(frames(check_output(["target/text_oracle", str(version)], input=raw)))
    out = list(frames(check_output([exe, "tx-text", str(version)], input=raw)))
    assert len(ref) == len(out) == len(cases)
    bad = 0
    for case, r, o in zip(cases, ref, out):
        r = GO.get(f"{case[0].decode()} {case[1].hex()}", r.decode()).encode()
        if r != o:
            bad += 1
            if bad <= 15:
                print(case[0], case[1][:16], r[:105], o[:105])
    print(version, len(cases), "cases", bad, "mismatches")
    assert bad == 0


if __name__ == "__main__":
    for version in (10, 9):
        run(version)
