"""Compare historical mint parameters and voting-power signals."""
from signed_redelegation import history
from protocol import fields,msg,num,frame,frames,oracle
from commit_vectors import exe,check_output


def methods():
    for name in ("GenesisTime","InflationRate","AnnualProvisions"):
        yield "mint.v1.Query/"+name,b""
    yield "signal.v1.Query/GetUpgrade",b""
    for n in (10,11):
        yield "signal.v1.Query/GetMissingValidators",num(1,n)
        yield "signal.v1.Query/VersionTally",num(1,n)


def check(net):
    records=history(net)
    h=0
    requests=[]
    probes=[]
    for r in records:
        requests.append(r)
        if next(fields(r))[0]!=11:continue
        h+=1
        for name,data in methods():
            q=msg(6,msg(1,data)+msg(2,b"/celestia."+name.encode())+num(3,h))
            requests.append(q)
            probes.append(q)
    expected=oracle(b"".join(map(frame,requests)))
    expected.sort(key=lambda row:next(fields(row[0]))[0]==6)
    actual=check_output([exe,"abci-signed"],input=b"".join(map(frame,records+probes)))
    for i,((q,a,_),r) in enumerate(zip(expected,frames(actual),strict=True)):
        assert a==r,(net,i,q[:80],a[:110],r[:110])
    print(net,len(probes),"signal and mint queries matched")


if __name__=="__main__":
    for name in ("staking-lifecycle","v9-upgrade","v9-upgrade-boundary"):
        check(name)
