"""Exercise the signed ante code on all reference ante vector suites."""
from base64 import b64decode
from collections import Counter
import codecs
import json
import subprocess
from protocol import fields, frame, frames, msg, num
from signed_replay import ROOT, values
from signed_check import TARGET


# Go JSON replaces each invalid UTF-8 byte in binary SDK error strings.
codecs.register_error("go_json", lambda err: ("\ufffd", err.start + 1))


def row(item):
    data = msg(1,item["store"].encode())+msg(2,b64decode(item["key"]))
    if item.get("value") is not None:
        data += msg(3,b64decode(item["value"]))
    return data


def records(items):
    return b"".join(msg(1,row(item)) for item in items or [])


def case(v):
    return (msg(1,b64decode(v["tx"]))+num(2,{"check":1,"simulate":2,"recheck":3}.get(v["mode"],0))+
            num(3,v["height"])+msg(4,v["chain_id"].encode())+msg(5,records(v["pre_delta"]))+
            msg(6,msg(1,num(2,max(0,v["max_gas"]))))+msg(7,v["node_min_gas_price"].encode())+
            num(8,len(b64decode(v.get("ctx_tx_bytes") or ""))))


def event(raw):
    attrs = [dict(fields(a)) for a in values(raw,2)]
    return {"type":dict(fields(raw))[1].decode(),
            "attrs":[{"key":a[1].decode(),"value":a.get(2,b"").decode()} for a in attrs]}


def compare(name):
    path = ROOT.parent/"antevectors"/(name+".json.zst")
    data = json.loads(subprocess.check_output(["zstd","-dc",path]))
    vectors = data["vectors"]
    stream = frame(records(data["base"]))+b"".join(frame(case(v)) for v in vectors)
    replies = frames(subprocess.check_output([TARGET/"celestia-signed","ante-vectors"],input=stream))
    failures = Counter()
    for v,reply in zip(vectors,replies,strict=True):
        e = v["expect"]
        f = dict(fields(reply))
        got = (f.get(1,0),f.get(8,b"").decode(),f.get(5,0),f.get(6,0),f.get(16,0),
               f.get(3,b"").decode(errors="go_json"))
        want = tuple(e[k] for k in ("code","codespace","gas_wanted","gas_used","priority","log"))
        if got != want:
            reason = "result"
        elif [event(x) for x in values(reply,7)] != (e["events"] or []):
            reason = "events"
        elif sorted(values(reply,10)) != sorted(map(row,e["writes"] or [])):
            reason = "writes"
        else:
            continue
        failures[v["name"].split("/")[0],reason] += 1
        print(v["name"],reason,got,want)
    print(name,len(vectors),sum(failures.values()),failures.most_common(14))
    assert not failures


if __name__=="__main__":
    compare("gas")
    compare("amino")
    compare("keys")
    compare("celestia")
    compare("basic")
    compare("modes")
    compare("multisig")
    compare("fuzz")
