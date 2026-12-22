"""Consensus time, block ID and block capacity oracle cases."""
from commit_vectors import corpus,run
from protocol import msg,num


def signed(tag,n):
    return num(tag,n%(1<<64))


def encode(c):
    if "proto" in c:
        return num(1,1)+msg(2,bytes.fromhex(c["proto"]))
    if "string" in c:
        return num(1,2)+signed(3,c["nanos"])
    if "vals" in c:
        return num(1,3)+signed(3,c["max_bytes"])+signed(4,c["evidence_bytes"])+num(5,c["vals"])
    if "weights" in c:
        q=num(1,4)+num(3,c["total"])
        for t,w in zip(c["times"],c["weights"],strict=True):
            if t:
                q+=msg(2,signed(1,t["seconds"])+num(2,t["nanos"])+num(3,w))
        return q
    return num(1,5)+signed(3,c["seconds"])+num(4,c["nanos"])


for kind,cases in corpus("ctypes/misc").items():
    for c,d in run("metadata",cases,encode):
        if kind=="block_ids":
            assert (d[1].decode(),d[2].hex(),d[3].decode(),bool(d.get(4)),bool(d.get(5)))==(
                c["string"],c["key"],c["validate_err"],c["is_zero"],c["is_complete"]),(c,d)
        elif kind=="durations":
            assert d[1].decode()==c["string"],(c,d)
        elif kind=="max_data":
            assert (d[1].decode(),d[2].decode(),d[3])==(c["result"],c["no_evidence"],c["commit_bytes"]),(c,d)
        else:
            t=c.get("result",c)
            assert (d[1].decode(),d[2].decode())==(t["canonical"],t["go_string"]),(t,d)
    print(len(cases),kind,"matched")
