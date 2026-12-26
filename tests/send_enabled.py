"""Compare genesis send overrides and paginated queries with the live Rust app."""
import json
from subprocess import check_output
from protocol import fields,frame,frames,msg,num,oracle
from signed_replay import ROOT
from commit_vectors import exe
from signed_scenario import without_logs


def custom(init,disabled=False):
    parts=[]
    for k,v in fields(init):
        if k==5:
            genesis=json.loads(v)
            bank=genesis["bank"]
            bank["params"]["send_enabled"]=[{"denom":"uatom","enabled":True},{"denom":"ufoo","enabled":False}]
            bank["send_enabled"]=[{"denom":"uatom","enabled":False},{"denom":"ubar","enabled":True}]
            if disabled: bank["send_enabled"].append({"denom":"utia","enabled":False})
            v=json.dumps(genesis,separators=(",",":")).encode()
        parts.append((num if isinstance(v,int) else msg)(k,v))
    return msg(5,b"".join(parts))


def run(net):
    records=oracle((ROOT/net/"abci.rec").read_bytes(),True)
    requests=[]
    for req,_,_ in records:
        tag,body=next(fields(req))
        if tag==5:requests.append(custom(body))
        if tag in (20,11):requests.append(req)
        if tag==11:break
    for data in [b"",msg(99,num(3,1)+num(4,1)),msg(99,num(5,1)+num(3,2)),
                 msg(99,msg(1,b"ubar")+num(3,1)),msg(1,b"utia"),
                 b"".join(msg(1,x) for x in [b"ufoo",b"uatom",b"ubar",b"ubar"])]:
        requests.append(msg(6,msg(1,data)+msg(2,b"/cosmos.bank.v1beta1.Query/SendEnabled")+num(3,1)))
    raw=b"".join(map(frame,requests))
    expected=oracle(raw)
    actual=check_output([exe,"abci-signed-latest"],input=raw)
    for i,((q,a,_),got) in enumerate(zip(expected,frames(actual),strict=True)):
        assert got==a,(net,i,a[:85],got[:85])
        if i>=3:assert next(fields(a))[0]==7
    print(net,"genesis overrides, first commitment and six SendEnabled queries matched")


def disabled(net):
    requests=[]
    found=False
    for req,_,_ in oracle((ROOT/net/"abci.rec").read_bytes(),True):
        tag,body=next(fields(req))
        if tag==5:requests.append(custom(body,True))
        if tag in (20,11):requests.append(req)
        if tag==20 and b"bank.v1beta1.MsgSend" in body:found=True
        if tag==11 and found:break
    raw=b"".join(map(frame,requests))
    expected=oracle(raw)
    assert b"transfers are currently disabled" in expected[-2][1]
    actual=check_output([exe,"abci-signed-latest"],input=raw)
    for i,((_,a,_),got) in enumerate(zip(expected,frames(actual),strict=True)):
        # Go has another text for a disabled denomination.
        a,got=without_logs(a),without_logs(got)
        assert got==a,(net,i,dict(fields(next(fields(a))[1])).get(2,b"")[:240],dict(fields(next(fields(got))[1])).get(2,b"")[:240])
    print(net,"signed disabled transfer, gas, fee and state matched")


if __name__=="__main__":
    for net in ("cli","v9-vesting"):
        disabled(net)
    for name in ("empty","v9-empty"):
        run(name)
