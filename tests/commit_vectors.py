"""Compare header diagnostics, commit hashes and five verification modes."""
import json
import os
from pathlib import Path
from subprocess import check_output
from protocol import frame,frames,fields,msg,num

root = Path(os.environ.get("CELESTIA_RS","../celestia-rs")) / "conformance/fixtures"
exe = "target/celestia-signed"


def corpus(name):
    return json.loads(check_output(["zstd","-dc",root/(name+".json.zst")]))


def run(kind,cases,encode):
    raw=b"".join(frame(encode(c)) for c in cases)
    replies=check_output([exe,"consensus",kind],input=raw)
    return zip(cases,(dict(fields(r)) for r in frames(replies)),strict=True)


def request(c):
    return (msg(1,bytes.fromhex(c["vals"]))+msg(2,bytes.fromhex(c["commit"]))+
            num(3,c["height"])+msg(4,bytes.fromhex(c["block_id"]))+
            msg(5,bytes.fromhex(c["trust_vals"]))+msg(6,c["chain_id"].encode())+
            num(7,c["trust_num"])+num(8,c["trust_den"]))


def check():
    failures=[]
    headers=corpus("ctypes/headers")["cases"]
    for i,(c,r) in enumerate(run("headers",headers,lambda x: bytes.fromhex(x["proto"]))):
        for tag,k in enumerate(["hash","validate_err","from_proto_err"],1):
            got=r.get(tag,b"").hex() if tag==1 else r[tag].decode()
            if got!=c[k]:failures.append((i,k,got,c[k]))
    commits=corpus("ctypes/commits")["cases"]
    for i,(c,r) in enumerate(run("commits",commits,request)):
        if r[1].hex()!=c["commit_hash"]:failures.append((i,"commit_hash"))
        for tag,k in enumerate(["validate_err","verify","light","light_all","trusting","trusting_all"],2):
            if bool(r.get(tag))!=(not c[k]):failures.append((i,k,c["label"],c[k][:65]))
    assert not failures,(len(failures),failures[:10])
    print(len(headers),"headers and",len(commits),"commits matched")


if __name__=="__main__":
    check()
