"""Compare frozen-account ante decisions with the tagged Go v11 release."""
import json
from pathlib import Path
import os
from subprocess import check_output

from protocol import fields, frame, frames, msg, num

root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs")) / "conformance/fixtures"
OWNER = "celestia1g4vjdrx32rq0vd4qckv4d93g05062lsprfdpmy"


def request(case):
    body = b"".join(
        msg(1, msg(1, m["type_url"].encode()) + msg(2, bytes.fromhex(m["value_hex"])))
        for m in case["messages"])
    fee = b"".join(
        msg(1, msg(1, c["denom"].encode()) + msg(2, c["amount"].encode()))
        for c in case["fee"])
    if case["granter"]:
        fee += msg(4, case["granter"].encode())
    raw = msg(1, case["chain"].encode()) + num(2, case["version"]) + msg(3, body) + msg(4, fee)
    if case["withdraw"]:
        raw += msg(5, case["withdraw"].encode()) + msg(6, OWNER.encode())
    return raw


if __name__ == "__main__":
    data = json.loads((root / "v11-frozen.json").read_text())
    assert data["app_commit"] == "58be8ae90d00518800df5506b3a1e988f009c1c6"
    cases = data["vectors"]
    raw = b"".join(frame(request(c)) for c in cases)
    replies = frames(check_output(["target/celestia-signed", "frozen-ante"], input=raw))
    for case, reply in zip(cases, replies, strict=True):
        got = dict(fields(reply))
        assert (got.get(2, b"").decode(), got.get(1, 0)) == (case["codespace"], case["code"]), \
            (case["name"], got)
    assert sum(c["code"] != 0 for c in cases) == 18
    print(len(cases), "frozen-account decisions matched Go v11.0.3")
