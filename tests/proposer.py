"""Compare complete validator set states, priorities and proposer rotation."""
from commit_vectors import corpus,exe
from protocol import msg,num,frame,frames,fields
import subprocess

ops=["init","inc","copy_inc","update","get_proposer","copy","rescale","proto_roundtrip","from_existing"]


def integer(k,n):
    return num(k,n%2**64) if n else b""


def validator(v):
    return (msg(1,bytes.fromhex(v["address"]))+msg(2,bytes.fromhex(v["pub_key"]))+
            integer(3,v["power"])+integer(4,v.get("priority",0)))


def request(c):
    raw=b"".join(msg(1,validator(v)) for v in c["vals"] or [])
    if c.get("proposer"):
        raw+=msg(2,validator(c["proposer"]))
    raw+=integer(3,c["init"]=="proto")
    for op in c["ops"] or []:
        data=integer(1,ops.index(op["op"]))+integer(2,op.get("times",0))+integer(3,op.get("diff_max",0))
        raw+=msg(4,data+b"".join(msg(4,validator(v)) for v in op.get("changes",[])))
    return raw


scenarios=corpus("ctypes/valsets")["scenarios"]
raw=b"".join(frame(request(c)) for c in scenarios)
replies=subprocess.check_output([exe,"consensus","valsets"],input=raw)
errors=[]
count=0
for i,(c,r) in enumerate(zip(scenarios,frames(replies),strict=True)):
    data=list(fields(r))
    if bool(dict(data).get(1))!=bool(c["init_err"]):
        errors.append((i,"init",c["label"]))
        continue
    if c["init_err"]:continue
    for j,(op,expected,(_,step)) in enumerate(zip(c["ops"] or [],c["steps"] or [],data,strict=True)):
        count+=1
        d=dict(fields(step))
        got=dict(state=d[2].hex(),proposer=d.get(3,b"").hex(),total_power=str(d.get(4,0)),
                 prio_hash=d.get(5,b"").hex(),hash=d[6].hex())
        if op["op"]=="get_proposer" and 3 in d:
            prio=(d.get(7,0)+2**63)%2**64-2**63
            got["got"]=got["proposer"]+":"+str(prio)
        mismatch=[k for k,v in got.items() if v!=expected.get(k,"")]
        if mismatch or bool(d.get(1))!=bool(expected["err"]):
            errors.append((i,j,op["op"],mismatch,d.get(1),expected["err"][:22]))
            break

assert not errors,errors[:10]
print(len(scenarios),"scenarios and",count,"transitions matched")
