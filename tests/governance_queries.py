"""Compare voting-time and completed v1 and legacy queries at historical roots."""
from signed_redelegation import history
from protocol import fields,frame,frames,msg,num,oracle
from commit_vectors import exe,check_output
from test_gov import voter


def check(net):
    signer=voter(net)
    records=history(net)
    h=0
    requests=[]
    probes=[]
    for r in records:
        requests.append(r)
        if next(fields(r))[0]!=11:continue
        h+=1
        cases=[("TallyResult",num(1,i)) for i in (1,2,3)]
        cases.extend([("Proposal",num(1,1)),("Proposals",b""),("Votes",num(1,1)),("Deposits",num(1,1))])
        if h in (9,10):
            cases.extend((name,b"") for name in ("Vote","Votes","Proposal","TallyResult","Deposit","Deposits","Params"))
            cases.append(("Params",msg(1,b"bad")))
        for name in ("Vote","Deposit"):
            cases.append((name,num(1,1)+msg(2,signer)))
            cases.append((name,num(1,1)))
        if h in (9,10):
            cases.extend(("Params",msg(1,p)) for p in (b"voting",b"deposit",b"tallying"))
        for name,data in cases:
            for ver in ("v1","v1beta1"):
                path=f"/cosmos.gov.{ver}.Query/{name}".encode()
                q=msg(6,msg(1,data)+msg(2,path)+num(3,h))
                probes.append(q)
                requests.append(q)
    expected=oracle(b"".join(map(frame,requests)))
    expected.sort(key=lambda row:next(fields(row[0]))[0]==6)
    actual=check_output([exe,"abci-signed"],input=b"".join(map(frame,records+probes)))
    errors={}
    for (q,a,_),r in zip(expected,frames(actual),strict=True):
        if a!=r:
            k,v=next(fields(q))
            path=dict(fields(v)).get(2,b"")
            diff=next((i for i,(x,y) in enumerate(zip(a,r)) if x!=y),0)
            errors.setdefault(path,(q[-4:].hex(),diff,a[:90],r[:90]))
    assert not errors,errors
    print(net,len(probes),"governance queries matched")


if __name__=="__main__":
    for net in ("gov","v9-gov"):
        check(net)
