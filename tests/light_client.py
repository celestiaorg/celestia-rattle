"""Run offline multi-provider light-client transcripts against the reference corpus."""
from commit_vectors import corpus,exe
from protocol import frame,frames,fields,msg,num,read_uint
import subprocess,sys


def request(c):
    data=(msg(1,c["chain_id"].encode())+num(2,c["trust_height"])+msg(3,bytes.fromhex(c["trust_hash"]))+
          num(4,c["trust_period"])+num(5,c["sequential"])+num(6,c["trust_num"])+num(7,c["trust_den"])+
          num(8,c["pruning_size"])+num(9,c["max_clock_drift"])+num(12,c["from_store"]))
    for p in c["providers"]:
        provider=num(1,p["dead"])+b"".join(msg(2,num(1,int(k))+msg(2,bytes.fromhex(v))) for k,v in (p["blocks"] or {}).items())
        data+=msg(10,provider)
    for b in c["pre_store"] or []:
        data+=msg(11,bytes.fromhex(b))
    for op in c["ops"] or []:
        kind=["verify_at_height","update","trusted","verify_header"].index(op["kind"])+1
        now=num(1,op["now"]["s"])+num(2,op["now"]["n"])
        data+=msg(13,num(1,kind)+num(2,op["height"]%2**64)+msg(3,now)+msg(4,bytes.fromhex(op.get("header",""))))
    return data


def decode(raw):
    src=iter(raw)
    out=[]
    while True:
        try:out.append(read_uint(src))
        except StopIteration:return out


def compare(c,raw):
    r=c["result"]
    names=[p["name"] for p in c["providers"]]
    reply=list(fields(raw))
    d=dict(reply)
    if bool(d.get(1))!=bool(r["init_err"]):yield ("init",d.get(1),r["init_err"][:30])
    ops=[dict(fields(b)) for k,b in reply if k==2]
    for i,(op,want) in enumerate(zip(ops,r["ops"] or [])):
        if (bool(op.get(1)),op.get(2,0),op.get(3,b"").hex())!=(bool(want["err"]),want["height"],want["hash"]):
            yield ("op",i,op.get(1),want["err"][:25])
    if len(ops)!=len(r["ops"] or []):yield ("op count",len(ops))
    store=[dict(fields(b)) for k,b in reply if k==3]
    if len(store)!=r["store_size"]:yield ("store size",len(store))
    if [(b[1],b[2].hex()) for b in store]!=[(b["height"],b["hash"]) for b in r["store"] or []]:yield ("store",[b[1] for b in store])
    if d.get(4) and (names[d[4]-1]!=r["primary"] or [names[b-1] for k,b in reply if k==5]!=(r["witnesses"] or [])):yield ("providers",)
    calls=dict(zip(names,[decode(b) for k,b in reply if k==6]))
    if calls!=r["calls"]:yield ("calls",calls)
    evidence=dict(zip(names,[[p.hex() for _,p in fields(b)] for k,b in reply if k==7]))
    if evidence!=r["evidence"]:yield ("evidence",[(n,len(x)) for n,x in evidence.items()])


def main():
    cases=corpus("light/client")
    indices=list(map(int,sys.argv[1:])) or range(len(cases))
    payload=b"".join(frame(request(cases[i])) for i in indices)
    outputs=subprocess.check_output([exe,"consensus","client"],input=payload)
    failures=0
    for i,raw in zip(indices,frames(outputs),strict=True):
        c=cases[i]
        errors=list(compare(c,raw))
        if errors:
            print(i,c["label"],str(errors)[:176])
            failures+=1
    print(len(indices)-failures,"of",len(indices),"client traces matched")
    assert failures==0


if __name__=="__main__":
    main()
