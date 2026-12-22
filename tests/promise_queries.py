"""Check Fibre payment promises before and after execution and expiration."""
from signed_redelegation import history,values
from protocol import fields,msg,num,frame,frames,oracle
from commit_vectors import exe,check_output


def promises(records):
    distinct=[]
    for r in records:
        k,v=next(fields(r))
        if k!=20:continue
        for tx in values(v,1):
            for m in values(dict(fields(tx))[1],1):
                if b"MsgPayForFibre" in m:
                    p=dict(fields(dict(fields(m))[2]))[2]
                    if p not in distinct:distinct.append(p)
    return distinct


def check():
    records=history("fibre")
    originals=promises(records)
    assert len(originals)==4
    variants=originals+[p[:-1]+bytes([p[-1]^1]) for p in originals]+[b""]
    queries=[]
    stream=[]
    height=0
    for r in records:
        stream.append(r)
        if next(fields(r))[0]!=11:continue
        height+=1
        for p in variants:
            q=msg(6,msg(1,msg(1,p))+msg(2,b"/celestia.fibre.v1.Query/ValidatePaymentPromise")+num(3,height))
            stream.append(q)
            queries.append(q)
    expected=oracle(b"".join(map(frame,stream)))
    expected.sort(key=lambda row:next(fields(row[0]))[0]==6)
    actual=check_output([exe,"abci-signed"],input=b"".join(map(frame,records+queries)))
    valid=0
    errors={}
    for i,((q,a,_),r) in enumerate(zip(expected,frames(actual),strict=True)):
        if i>=len(records) and not dict(fields(next(fields(a))[1])).get(1):valid+=1
        if r!=a:errors.setdefault(a[:42],(i,a[:200],r[:200]))
    assert not errors,errors
    assert valid>0
    print(len(queries),"Fibre promise queries matched,",valid,"valid")


if __name__=="__main__":
    check()
