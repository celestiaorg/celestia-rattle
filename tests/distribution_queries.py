"""Requery old rewards after all blocks, compared to Rust at each commit."""
import json
import subprocess
import sys
from protocol import fields,frame,frames,msg,num,oracle
from signed_replay import ROOT
from commit_vectors import exe


def routes(g):
    val=g["genutil"]["gen_txs"][0]["body"]["messages"][0]["validator_address"]
    sender=next(b["address"] for b in g["bank"]["balances"] if b["address"].removeprefix("celestia1")[:-6]==val.removeprefix("celestiavaloper1")[:-6])
    op=msg(1,val.encode())
    acc=msg(1,sender.encode())
    yield "ValidatorDistributionInfo",op
    yield "DelegationRewards",acc+msg(2,val.encode())
    yield "DelegationTotalRewards",acc
    yield "DelegatorValidators",acc
    for data in (b"",num(3,1000),num(2,1)+num(3,1000)+msg(4,num(3,1)+num(4,1)+num(5,1))):
        yield "ValidatorSlashes",op+data


def check(net):
    requests=[]
    queries=[]
    height=0
    for r,_,_ in oracle((ROOT/net/"abci.rec").read_bytes(),True):
        tag,v=next(fields(r))
        if tag not in (5,11,20):continue
        requests.append(r)
        if tag==5:
            methods=list(routes(json.loads(dict(fields(v))[5])))
        if tag==11:
            height+=1
            for name,data in methods:
                p=b"/cosmos.distribution.v1beta1.Query/"+name.encode()
                q=msg(6,msg(1,data)+msg(2,p)+num(3,height))
                requests.append(q)
                queries.append(q)
    expected=oracle(b"".join(map(frame,requests)))
    ordered=[(q,a) for q,a,_ in expected if next(fields(q))[0]!=6]+[(q,a) for q,a,_ in expected if next(fields(q))[0]==6]
    data=b"".join(frame(q) for q,_ in ordered)
    output=subprocess.check_output([exe,"abci-signed"],input=data)
    for i,((q,a),r) in enumerate(zip(ordered,frames(output),strict=True)):
        assert r==a,(net,i,q[:170],r[:160],a[:160])
    print(net,len(queries),"historical reward and slash queries matched")


if __name__=="__main__":
    for name in sys.argv[1:] or ("staking","v9-staking","evidence","staking-lifecycle"):
        check(name)
