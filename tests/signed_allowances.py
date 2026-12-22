"""Mixed-denomination sponsorship through Basic, Periodic and AllowedMsg allowances."""
import json
from cryptography.hazmat.primitives.asymmetric import ec
from signed_check import sign,address
from signed_redelegation import history,values
from test_bank import send
from protocol import fields,msg,num,frame,frames,oracle
from commit_vectors import exe,check_output

PREFIX=b"/cosmos.feegrant.v1beta1."


def pack(kind,body):
    return msg(1,PREFIX+kind)+msg(2,body)


def coins(tag,atom,tia):
    return b"".join(msg(tag,msg(1,d)+msg(2,str(n).encode())) for d,n in [(b"uatom",atom),(b"utia",tia)] if n)


def check(net,kind):
    records=history(net)
    init=dict(fields(next(fields(records[0]))[1]))
    g=json.loads(init[5])
    keys=[ec.generate_private_key(ec.SECP256K1()) for _ in range(2)]
    a,b=map(address,keys)
    for i,addr in enumerate((a,b),2):
        g["auth"]["accounts"].append(dict(g["auth"]["accounts"][0],address=addr.decode(),pub_key=None,account_number=str(i),sequence="0"))
        g["bank"]["balances"].append({"address":addr.decode(),"coins":[{"denom":"uatom","amount":"100"},{"denom":"utia","amount":"1000000"}]})
    g["bank"]["supply"][0]["amount"]=str(int(g["bank"]["supply"][0]["amount"])+2000000)
    g["bank"]["supply"].insert(0,{"denom":"uatom","amount":"200"})
    reqs=[msg(5,msg(1,init[1])+msg(2,init[2])+msg(3,init[3])+msg(5,json.dumps(g).encode())+num(6,init[6]))]
    v9=net.startswith("v9")
    basic=coins(1,12,30000)
    grant=pack(b"BasicAllowance",basic)
    if kind=="periodic":
        reset=dict(fields(next(fields(records[1]))[1]))[6]
        grant=pack(b"PeriodicAllowance",msg(1,basic)+msg(2,num(1,1))+coins(3,9,18000)+coins(4,9,18000)+msg(5,reset))
    if kind=="limited":
        grant=pack(b"AllowedMsgAllowance",msg(1,grant)+msg(2,b"/cosmos.bank.v1beta1.MsgSend"))
    change=pack(b"MsgGrantAllowance",msg(1,a)+msg(2,b)+msg(3,grant))
    first=sign(keys[0],a,seq=0,account=2,chain=init[2],messages=[change],fee_amount=10000)
    txs=[first]
    if not v9:
        txs.append(sign(keys[1],b,seq=0,account=3,chain=init[2],messages=[send(b,a,5)],fee_coins=[(b"uatom",1),(b"utia",10000)],granter=a))
    txs.append(sign(keys[1],b,seq=0,account=3,chain=init[2],messages=[send(b,a,5)],fee_amount=40000,granter=a))
    if kind=="limited":
        denied=msg(1,b"/cosmos.distribution.v1beta1.MsgSetWithdrawAddress")+msg(2,msg(1,b)+msg(2,a))
        txs.append(sign(keys[1],b,seq=0,account=3,chain=init[2],messages=[denied],fee_amount=10000,granter=a))
    for i,n in enumerate([3,9,0]):
        amounts=([(b"uatom",n)] if n and v9 else [])+[(b"utia",10000)]
        txs.append(sign(keys[1],b,seq=i,account=3,chain=init[2],messages=[send(b,a,5)],fee_coins=amounts,granter=a))
    for h,tx in enumerate(txs,1):
        body=next(fields(records[2*h-1]))[1]
        reqs.extend([msg(20,msg(1,tx)+body),msg(11),msg(6,msg(1,msg(1,b))+msg(2,PREFIX+b"Query/Allowances"))])
    raw=b"".join(map(frame,reqs))
    expected=oracle(raw)
    actual=check_output([exe,"abci-signed"],input=raw)
    for i,((q,r,_),got) in enumerate(zip(expected,frames(actual),strict=True)):
        if next(fields(q))[0]==20:
            result=lambda v: dict(fields(values(next(fields(v))[1],2)[0]))
            want=result(r)
            if i==4 and not v9:
                assert b"fee must be denominated in utia" in want[3]
            elif i==(4 if v9 else 7):
                assert want[1]==2 and want[8]==b"feegrant" and b"fee limit exceeded" in want[3]
            elif kind=="limited" and i==(7 if v9 else 10):
                assert want[1]==7 and b"message not allowed" in want[3]
            else: assert not want.get(1),(i,want.get(3))
            assert got==r,(i,[(k,str(want.get(k))[:100],str(result(got).get(k))[:100]) for k in set(want)|set(result(got)) if want.get(k)!=result(got).get(k)])
        assert r==got,(i,r[:120],got[:120])
    print(net,kind,"mixed-coin grants, sponsored fees and limits matched")


if __name__=="__main__":
    for net in ("empty","v9-empty"):
        for kind in ("basic","periodic","limited"):
            check(net,kind)
