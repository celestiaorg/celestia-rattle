"""Verify contiguous signed chains independently of ABCI replay."""
import subprocess
from commit_vectors import corpus,exe
from protocol import frame,frames,msg,num,fields


def payload(c):
    return b"".join(msg(i,bytes.fromhex(c[k])) for i,k in enumerate(("block","vals","commit"),1))


def altered(raw,change):
    q=dict(fields(raw))
    block=dict(fields(q[1]))
    h=dict(fields(block[1]))
    change(h)
    block[1]=b"".join((num if isinstance(x,int) else msg)(k,x) for k,x in h.items())
    q[1]=b"".join(msg(k,x) for k,x in block.items())
    return b"".join(msg(k,x) for k,x in q.items())


def check(name):
    cases=corpus("ctypes/real-blocks-"+name)["blocks"]
    data=list(map(payload,cases))
    h=dict(fields(dict(fields(bytes.fromhex(cases[0]["block"])))[1]))
    cmd=[exe,"verify-chain",h[2].decode(),h[8].hex()]
    raw=subprocess.check_output(cmd,input=b"".join(map(frame,data)))
    for c,s in zip(cases,frames(raw),strict=True):
        assert s==msg(1,bytes.fromhex(c["block_id_hash"]))+msg(2,num(1,c["parts_total"])+msg(2,bytes.fromhex(c["parts_hash"])))

    def reject(records,reason):
        result=subprocess.run(cmd,input=b"".join(map(frame,records)),capture_output=True)
        assert result.returncode==2 and reason in result.stderr and not result.stdout,result.stderr

    reject([],b"empty chain")
    reject(data[:1]+data[2:3],b"non-contiguous")
    reject(data[:1]*2,b"non-contiguous")
    reject([data[0],altered(data[1],lambda x:x.update({5:b""}))],b"invalid parent")
    reject([data[0],altered(data[1],lambda x:x.update({4:num(1,4000000000)}))],b"wrong median")
    print(name,len(data),"linked commits and five rejection cases matched")


if __name__=="__main__":
    for network in ("empty","blob"):
        check(network)
