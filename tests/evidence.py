"""CometBFT evidence identities, ABCI projection and verification with trusted history."""
import json
from subprocess import check_output
from commit_vectors import corpus,exe,root
from protocol import frame,frames,fields,msg,num


def historical(c,chain):
    q=msg(1,bytes.fromhex(c["evidence"]))+msg(2,chain.encode())
    for i,k in enumerate(("last_block_height","last_block_time_unix_ns","max_age_num_blocks","max_age_duration_ns","store_height"),3):
        q+=num(i,c[k])
    for tag,name,key in ((8,"headers","header"),(9,"vals","vals")):
        for r in c[name] or []:
            entry=num(1,r["height"])+msg(2,bytes.fromhex(r[key]))
            if r.get("commit"):
                entry+=msg(3,bytes.fromhex(r["commit"]))
            q+=msg(tag,entry)
    return q


def main():
    v=corpus("ctypes/evidence")
    history=json.loads((root/"evidence/vectors.json").read_text())
    queries=[msg(1,bytes.fromhex(c["proto"])) for c in v["cases"]]
    queries.extend(msg(10,b"".join(msg(1,bytes.fromhex(v["valid"][i])) for i in c["items"] or [])) for c in v["lists"])
    queries.extend(historical(c,history["chain_id"]) for c in history["cases"])
    result=check_output([exe,"consensus","evidence"],input=b"".join(map(frame,queries)))
    failures=[]
    for c,r in zip(v["cases"]+v["lists"]+history["cases"],frames(result),strict=True):
        d=dict(fields(r))
        bad=[]
        if "hash" in c and d[1].hex()!=c["hash"]: bad.append("hash")
        if "height" in c and d.get(2,0)!=c["height"]%(1<<64): bad.append("height")
        if "label" in c:
            if bool(d.get(4))!=bool(c["from_proto_err"]): bad.append("decode")
            if "validate_err" in c and bool(d.get(4))!=bool(c["validate_err"]): bad.append("basic")
            if bool(d.get(5))!=bool(c.get("check_err")): bad.append("history")
            if c.get("abci") is not None and [x.hex() for k,x in fields(r) if k==3]!=c["abci"]: bad.append("abci")
        if bad: failures.append((c.get("label"),bad,d.get(4),d.get(5)))
    assert not failures,(len(failures),failures[:6])
    print(len(v["cases"]),"evidence records,",len(v["lists"]),"roots,",len(history["cases"]),"history checks matched")


if __name__=="__main__":
    main()
