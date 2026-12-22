"""Check public canonical documents and validator transitions without signing."""
from base64 import b64decode
from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import check_output
from protocol import fields, frames, frame, msg, num

root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs")) / "conformance/fixtures"
exe = "target/celestia-signed"

for case in json.loads((root / "tendermint-types/canonical-sign-bytes.json").read_text())["cases"]:
    kind = "vote" if "vote_proto_hex" in case else "proposal"
    data = bytes.fromhex(case[kind+"_proto_hex"])
    doc = check_output([exe, "canonical", case["chain_id"]], input=data)
    assert doc.hex() == case[kind+"_sign_bytes_hex"]
    if kind == "vote":
        ext = check_output([exe, "canonical-extension", case["chain_id"]], input=data)
        assert ext.hex() == case["vote_extension_sign_bytes_hex"]

corpus = json.loads((root / "consensus/privval.json").read_text())
pub = b64decode(json.loads(corpus["key"])["pub_key"]["value"])
cmd = [exe, "validator-audit", corpus["chain_id"], pub.hex()]


def record(item):
    op = item["op"]
    index = op["block"]
    block = b""
    if index:
        digest = sha256(bytes([index])).digest()
        block = msg(1, digest) + msg(2, num(1, 3*index) + msg(2, sha256(digest).digest()))
    time = num(1, op["seconds"]) + num(2, op["nanos"])
    kind = {"prevote":1, "precommit":2, "proposal":32}[op["kind"]]
    raw = num(1,kind) + num(2,op["height"]) + num(3,op["round"])
    sig = bytes.fromhex(item["signature"])
    if kind == 32:
        return raw + num(4,op["pol_round"] % 2**64) + msg(5,block) + msg(6,time) + msg(7,sig)
    return (raw + msg(4,block) + msg(5,time) + msg(8,sig)
            + msg(9,bytes.fromhex(op["extension"])) + msg(10,bytes.fromhex(item["ext_signature"])))


records = [record(item) for item in corpus["results"]]


def audit(items):
    return [dict(fields(r)) for r in frames(check_output(cmd, input=b"".join(map(frame,items))))]


answers = audit(records)
for i,(item,a) in enumerate(zip(corpus["results"],answers,strict=True)):
    assert a.get(1,b"").decode() == item["err"], (i,a.get(1),item["err"])
    state = json.loads(item["state"])
    assert (a.get(2,0),a.get(3,0),a.get(4,0)) == (int(state["height"]),state["round"],state["step"])
    assert a[5] == bytes.fromhex(state["signbytes"]), i
    assert a[6] == b64decode(state["signature"]), i
    if not item["err"]:
        t = dict(fields(a[7]))
        assert (t.get(1,0), t.get(2,0)) == (item["seconds"],item["nanos"])
for i,key in [(0,"signature"),(9,"ext_signature")]:
    bad = record(dict(corpus["results"][i],**{key:"00"*64}))
    before,after = audit([bad,records[i]])
    assert b"invalid" in before[1] and not before[5] and after == answers[i]
print(len(records), "validator transitions, canonical documents and invalid signature retries matched")
