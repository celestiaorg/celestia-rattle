"""Verify exact and indexed staking reads before, during and after redelegation."""
from subprocess import check_output
from signed_redelegation import history,values
from protocol import fields,frame,frames,msg,num,oracle
from commit_vectors import exe


def routes(records):
    for req in records:
        k,body=next(fields(req))
        if k!=20:continue
        for tx in values(body,1):
            for m in values(dict(fields(tx))[1],1):
                if b"MsgBeginRedelegate" not in m:continue
                d=dict(fields(dict(fields(m))[2]))
                yield b"".join(msg(k,d[k]) for k in (1,2,3))
                for key in (1,2):
                    yield msg(key,d[key])
                    yield msg(key,d[key])+msg(4,num(3,1)+num(4,1)+num(5,1))


def check(net):
    records=history(net)
    methods=list(routes(records))
    assert methods
    inputs=[]
    probes=[]
    height=0
    for req in records:
        inputs.append(req)
        if next(fields(req))[0]==11:
            height+=1
            for data in methods:
                q=msg(6,msg(1,data)+msg(2,b"/cosmos.staking.v1beta1.Query/Redelegations")+num(3,height))
                inputs.append(q)
                probes.append(q)
    expected=oracle(b"".join(map(frame,inputs)))
    expected.sort(key=lambda row:next(fields(row[0]))[0]==6)
    output=check_output([exe,"abci-signed"],input=b"".join(map(frame,records+probes)))
    active=0
    for i,((q,a,_),r) in enumerate(zip(expected,frames(output),strict=True)):
        assert r==a,(net,i,q[:100],r[:180],a[:180])
        if i>=len(records) and len(dict(fields(next(fields(r))[1])).get(7,b""))>100:active+=1
    assert active
    print(net,len(probes),"redelegation queries matched,",active,"with entries")


if __name__=="__main__":
    for net in ("staking","v9-staking","staking-lifecycle"):
        check(net)
