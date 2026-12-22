"""Exercise signed circuit transactions, intra-block visibility and rollback."""
import json
from cryptography.hazmat.primitives.asymmetric import ec
from signed_check import sign,address
from test_bank import send
from signed_redelegation import history,values
from protocol import msg,num,fields,oracle,frame,frames
from commit_vectors import exe,check_output


def check(net):
    records=history(net)
    init=dict(fields(next(fields(records[0]))[1]))
    g=json.loads(init[5])
    keys=[ec.generate_private_key(ec.SECP256K1()) for _ in range(2)]
    a,b=map(address,keys)
    for i,addr in enumerate((a,b),2):
        g["auth"]["accounts"].append(dict(g["auth"]["accounts"][0],address=addr.decode(),pub_key=None,account_number=str(i),sequence="0"))
        g["bank"]["balances"].append({"address":addr.decode(),"coins":[{"denom":"utia","amount":"1000000"}]})
    g["bank"]["supply"][0]["amount"]=str(int(g["bank"]["supply"][0]["amount"])+2000000)
    g["circuit"]["account_permissions"]=[{"address":a.decode(),"permissions":{"level":"LEVEL_SUPER_ADMIN"}}]
    reqs=[msg(5,msg(1,init[1])+msg(2,init[2])+msg(3,init[3])+msg(5,json.dumps(g).encode())+num(6,init[6]))]
    def tx(who,seq,*items):
        return sign(keys[who],(a,b)[who],seq=seq,account=2+who,chain=init[2],messages=items,gas=300000,fee_amount=10000)
    target=b"/cosmos.bank.v1beta1.MsgSend"
    other=b"/cosmos.bank.v1beta1.MsgMultiSend"
    def change(action,who,*urls):
        name=b"/cosmos.circuit.v1.Msg"+action+b"CircuitBreaker"
        return msg(1,name)+msg(2,msg(1,who)+b"".join(msg(3 if action==b"Reset" else 2,u) for u in urls))
    grant=msg(1,b"/cosmos.circuit.v1.MsgAuthorizeCircuitBreaker")+msg(2,msg(1,a)+msg(2,b)+msg(3,num(1,1)+msg(2,target)))
    trip=change(b"Trip",b,target)
    reset=change(b"Reset",b,target)
    cases=[[tx(1,0,trip)],[tx(0,0,grant)],[tx(1,1,change(b"Trip",b,target,other))],
           [tx(1,2,trip),tx(0,1,send(a,b,1))],[tx(1,3,trip)],[tx(1,4,reset)],
           [tx(1,5,reset)],[tx(1,6,trip,send(b,a,1))],[tx(1,7,send(b,a,1))]]
    for h,txs in enumerate(cases,1):
        body=next(fields(records[2*h-1]))[1]
        reqs.extend([msg(20,b"".join(msg(1,t) for t in txs)+body),msg(11)])
        for name,data in [(b"DisabledList",b""),(b"Account",msg(1,b))]:
            reqs.append(msg(6,msg(1,data)+msg(2,b"/cosmos.circuit.v1.Query/"+name)))
    raw=b"".join(map(frame,reqs))
    expected=oracle(raw)
    actual=check_output([exe,"abci-signed"],input=raw)
    failures=[]
    codes=[]
    for i,((q,r,_),got) in enumerate(zip(expected,frames(actual),strict=True)):
        if next(fields(q))[0]==20:
            def results(reply):
                return [dict(fields(x)) for x in values(next(fields(reply))[1],2)]
            codes.extend(x.get(1,0) for x in results(r))
            if r!=got:
                for x,y in zip(results(r),results(got),strict=True):
                    if x!=y:failures.append((i,[(k,str(x.get(k))[:135],str(y.get(k))[:135]) for k in set(x)|set(y) if x.get(k)!=y.get(k)]))
        if got!=r:failures.append((i,"reply"))
    print(net,codes)
    assert not failures,failures[:9]
    assert codes==[4,0,4,0,1,1,0,1,1,0]


if __name__=="__main__":
    for name in ("empty","v9-empty"):
        check(name)
