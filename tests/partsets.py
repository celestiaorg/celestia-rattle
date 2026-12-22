"""PartSet construction and verification with the ctypes mutation corpus."""
from hashlib import sha256
from subprocess import check_output
from commit_vectors import corpus,exe
from protocol import fields,frame,frames,msg,num


def run(requests):
    return frames(check_output([exe,"consensus","parts"],input=b"".join(map(frame,requests))))


def pattern(c):
    unit=bytes((i*31+c["seed"]*7)%251 for i in range(251))
    return (unit*(1+c["len"]//251))[:c["len"]]


def flip(b,i):
    return b[:i]+bytes([b[i]^1])+b[i+1:]


def mutate(raw,kind):
    part=dict(fields(raw))
    i=part.get(1,0)
    data=part[2]
    proof=dict(fields(part[3]))
    aunts=[a for k,a in fields(part[3]) if k==4]
    if kind=="flip_byte": data=flip(data,len(data)//2)
    if kind=="truncate": data=data[:-1]
    if kind=="extend": data+=b"\0"
    if kind=="aunt" and aunts: aunts[0]=flip(aunts[0],0)
    if kind=="leaf": proof[3]=flip(proof[3],0)
    p=num(1,proof[1]+(kind=="proof_total"))+num(2,i+(kind=="proof_index"))
    p+=msg(3,proof[3])+b"".join(msg(4,a) for a in aunts)
    return num(1,i+(kind=="part_index"))+msg(2,data)+msg(3,p)


def main():
    v=corpus("ctypes/partsets")
    cases=v["cases"]
    replies=run(num(1,c["part_size"])+msg(2,pattern(c)) for c in cases)
    adds=[]
    for c,r in zip(cases,replies,strict=True):
        d=dict(fields(r))
        assert bool(c["err"])==bool(d.get(6)),c["seed"]
        if c["err"]: continue
        assert d[1].hex()==c["hash"]
        parts=[p for k,p in fields(r) if k==2]
        assert len(parts)==c["total"]
        assert [sha256(p).hexdigest()[:16] for p in parts]==c["part_hashes"]
        assert [dict(fields(p))[3].hex() for i,p in enumerate(parts) if i<4 or i==len(parts)-1]==c["proofs"]
        q=num(1,c["part_size"])+num(3,len(parts))+msg(4,d[1])
        adds.append(q+b"".join(msg(5,mutate(parts[o["index"]],o["kind"])) for o in c["adds"]))
    for c,r in zip((c for c in cases if not c["err"]),run(adds),strict=True):
        d=dict(fields(r))
        expected=[{"true":1,"false":2}.get(o["result"],3) for o in c["adds"]]
        assert [a for k,a in fields(r) if k==3]==expected,c["seed"]
        assert d.get(4,0)==c["count"] and d.get(5,0)==c["byte_size"]
        assert (7 in d)==c["complete"]
        if c["complete"]: assert d[7]==pattern(c) and sha256(d[7]).hexdigest()==c["bytes_hash"]
    q=num(1,65536)+b"".join(msg(5,bytes.fromhex(p["proto"])) for p in v["parts"])
    assert [x==3 for k,x in fields(next(run([q]))) if k==3]==[bool(p["from_proto_err"]) for p in v["parts"]]
    print(len(cases),"part sets,",len(v["parts"]),"part decode decisions matched")


if __name__=="__main__":
    main()
