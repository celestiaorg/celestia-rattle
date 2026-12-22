"""Historical circuit permissions, module versions and subspace metadata."""
import json
from signed_redelegation import history
from commit_vectors import check_output,exe
from protocol import fields,msg,num,frame,frames,oracle
from test_bank import A,B


def bootstrap(req):
    out=b""
    for k,v in fields(next(fields(req))[1]):
        if k==5:
            app=json.loads(v)
            app["circuit"]["account_permissions"]=[
                {"address":A.decode(),"permissions":{"level":"LEVEL_SUPER_ADMIN"}},
                {"address":B.decode(),"permissions":{"level":"LEVEL_SOME_MSGS","limit_type_urls":["/cosmos.bank.v1beta1.MsgSend"]}}]
            app["circuit"]["disabled_type_urls"]=["/cosmos.bank.v1beta1.MsgSend","/cosmos.bank.v1beta1.MsgMultiSend"]
            v=json.dumps(app,separators=(",",":")).encode()
        out+=(num if isinstance(v,int) else msg)(k,v)
    return msg(5,out)


def methods():
    yield "params.v1beta1.Query/Subspaces",b""
    yield "params.v1beta1.Query/Params",b""
    for key in (b"",b"bank",b"fibre",b"unknown"):
        yield "upgrade.v1beta1.Query/ModuleVersions",msg(1,key)
    yield "upgrade.v1beta1.Query/Authority",b""
    yield "upgrade.v1beta1.Query/UpgradedConsensusState",num(1,7)
    for addr in (A,B):
        yield "circuit.v1.Query/Account",msg(1,addr)
    yield "circuit.v1.Query/Accounts",b""
    yield "circuit.v1.Query/Accounts",msg(1,num(3,1)+num(4,1)+num(5,1))
    yield "circuit.v1.Query/DisabledList",b""


def check(net):
    records=history(net)
    if net.endswith("empty"):records[0]=bootstrap(records[0])
    h=0
    requests=[]
    probes=[]
    for r in records:
        requests.append(r)
        if next(fields(r))[0]!=11:continue
        h+=1
        for method,data in methods():
            q=msg(6,msg(1,data)+msg(2,b"/cosmos."+method.encode())+num(3,h))
            requests.append(q)
            probes.append(q)
    expected=oracle(b"".join(map(frame,requests)))
    expected.sort(key=lambda row:next(fields(row[0]))[0]==6)
    actual=check_output([exe,"abci-signed"],input=b"".join(map(frame,records+probes)))
    for i,((q,a,_),r) in enumerate(zip(expected,frames(actual),strict=True)):
        assert r==a,(net,i,q[:100],a[:110],r[:110])
    print(net,len(probes),"queries and commitments matched")


if __name__=="__main__":
    for net in ("empty","v9-empty","v9-upgrade"):
        check(net)
