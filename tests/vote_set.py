"""Rebuild devnet commits from individual signed precommits."""
from hashlib import sha256
from subprocess import check_output
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from commit_vectors import corpus,exe
from protocol import frame,frames,fields,msg,num


def run(chain,h,r,kind,vals,root,ops,enable=0):
    raw=(msg(1,chain)+num(2,h)+num(3,r)+num(4,kind)+msg(5,vals)+msg(6,root)+num(7,enable)+
         b"".join(msg(8,o) for o in ops))
    data=check_output([exe,"consensus","vote-set"],input=frame(raw))
    result=list(fields(next(frames(data))))
    return dict(result),[dict(fields(b)) for k,b in result if k==1]


count=0
for name in ("empty","blob"):
    for c in corpus("ctypes/real-blocks-"+name)["blocks"]:
        header=dict(fields(dict(fields(bytes.fromhex(c["block"])))[1]))
        commit=bytes.fromhex(c["commit"])
        parts=list(fields(commit))
        d=dict(parts)
        votes=[]
        for i,sig in enumerate(v for k,v in parts if k==4):
            s=dict(fields(sig))
            if s[1]==1:continue
            v=(num(1,2)+num(2,d[1])+num(3,d.get(2,0))+msg(4,d[3] if s[1]==2 else msg(2))+
               msg(5,s[3])+msg(6,s[2])+num(7,i)+msg(8,s[4]))
            votes.append(msg(1,v))
        got,steps=run(header[2],d[1],d.get(2,0),2,bytes.fromhex(c["vals"]),header[8],votes[::-1])
        assert got.get(3)==commit,(name,c["height"],[s.get(2) for s in steps])
        count+=1

chain=b"test"
keys=[Ed25519PrivateKey.generate() for _ in range(4)]
pub=[k.public_key().public_bytes_raw() for k in keys]
addr=[sha256(p).digest()[:20] for p in pub]
vals=[msg(1,a)+msg(2,msg(1,p))+num(3,1) for a,p in zip(addr,pub)]
vs=b"".join(msg(1,v) for v in vals)+msg(2,vals[0])
root=check_output([exe,"consensus","validator_set"],input=vs)
a,b=[msg(1,bytes([i])*32)+msg(2,num(1,1)+msg(2,b"p"*32)) for i in (1,2)]
nil=msg(2)


def vote(i,bid,kind=2,ext=False,wrong=False):
    ts=num(1,1712345678)
    doc=num(1,kind)+b"\x11"+(3).to_bytes(8,"little")+(msg(4,bid) if bid!=nil else b"")+msg(5,ts)+msg(6,chain)
    sig=keys[i].sign(frame(doc))
    raw=num(1,kind)+num(2,3)+msg(4,bid)+msg(5,ts)+msg(6,addr[i])+num(7,i)+msg(8,sig)
    if ext:
        doc=msg(1,b"extension")+b"\x11"+(3).to_bytes(8,"little")+msg(4,chain)
        raw+=msg(9,b"extension")+msg(10,keys[(i+int(wrong))%4].sign(frame(doc)))
    return msg(1,raw)


def claim(bid):
    return msg(2,b"peer")+msg(3,bid)


got,steps=run(chain,3,0,2,vs,root,[vote(0,a),vote(0,a),vote(1,b),vote(2,b),vote(0,b),claim(b),claim(a),vote(0,b),vote(3,nil)])
assert 1 not in steps[1] and steps[1][3]==1
assert steps[3][4]==1 and 5 not in steps[3]
assert steps[4][2]==b"conflicting vote" and 1 not in steps[4]
assert steps[6][2]==b"conflicting peer claim"
assert steps[7][1]==1 and steps[7][3]==3 and steps[7][5]==b and steps[7][6]==dict(fields(vote(0,a)))[1]
assert got[2]==b and steps[8][3]==4
proof=msg(1,vs)+msg(2,got[3])+num(3,3)+msg(4,b)
assert check_output([exe,"verify-commit",chain,root.hex()],input=proof)

got,steps=run(chain,3,0,2,vs,root,[vote(0,a),vote(0,a,ext=True,wrong=True)]+[vote(i,a,ext=True) for i in range(3)],3)
assert all(x[2]==b"invalid extension" for x in steps[:2])
assert got[2]==a and got[3]!=got[4]
for kind,bid in [(1,b),(2,nil)]:
    got,_=run(chain,3,0,kind,vs,root,[vote(i,bid,kind) for i in range(3)])
    assert got[2]==bid and 3 not in got
print(count,"commits rebuilt, conflicts, duplicates, peer claims and vote extensions matched")
