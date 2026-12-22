"""Read-only module account materialization across app versions."""
from subprocess import check_output
from protocol import oracle,msg,num,fields,frame,frames
from signed_replay import ROOT
from commit_vectors import exe


def check(name):
    requests=[]
    probes=0
    prefix=b"/cosmos.auth.v1beta1.Query/ModuleAccount"
    height=0
    for req,_,_ in oracle((ROOT/name/"abci.rec").read_bytes(),True):
        tag,_=next(fields(req))
        if tag not in (5,20,11):continue
        requests.append(req)
        if tag==11:
            height+=1
            if height not in (1,5,12,20):continue
            for module in (b"",b"gov",b"mint",b"transfer",b"warp",b"forwarding",b"fibre",b"unknown",b""):
                route=prefix+(b"ByName" if module else b"s")
                data=msg(1,msg(1,module)) if module else b""
                requests.append(msg(6,data+msg(2,route)+num(3,height)))
                probes+=1
        if height>=21:break
    raw=b"".join(map(frame,requests))
    expected=oracle(raw)
    actual=check_output([exe,"abci-signed-latest"],input=raw)
    for i,((req,a,_),r) in enumerate(zip(expected,frames(actual),strict=True)):
        assert r==a,(name,i,req[:80],len(r),len(a),r[:90],a[:90])
    print(name,probes,"module queries and subsequent commitments matched")


if __name__=="__main__":
    for name in ("empty","v9-empty","v9-upgrade"):
        check(name)
