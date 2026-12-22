"""Exercise signed Warp synthetic issuance, redemption and token administration."""
import json
from cryptography.hazmat.primitives.asymmetric import ec
from signed_check import sign,address
from signed_check import public
import hashlib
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
    reqs=[msg(5,msg(1,init[1])+msg(2,init[2])+msg(3,init[3])+msg(5,json.dumps(g).encode())+num(6,init[6]))]
    def tx(who,seq,*items):
        return sign(keys[who],(a,b)[who],seq=seq,account=2+who,chain=init[2],messages=items,gas=300000,fee_amount=10000)
    def identifier(prefix,kind=0,index=0):
        raw=prefix.ljust(20,b"\0")+kind.to_bytes(4)+index.to_bytes(8)
        return b"0x"+raw.hex().encode()
    ism=identifier(b"router_ism")
    mailbox=identifier(b"hyperlane")
    hook=identifier(b"router_post_dispatch")
    merkle=identifier(b"router_post_dispatch",3,1)
    token=identifier(b"router_app",2)
    router=b"0x"+b"ab"*32
    def call(name,data,who=a):
        return msg(1,b"/hyperlane."+name+b".v1.Msg"+data[0])+msg(2,msg(1,who)+data[1])
    def core(name,data):
        return call(b"core",(name,data))
    def warp(name,data,who=a):
        return call(b"warp",(name,msg(2,token)+data),who)
    setup=[call(b"core.interchain_security",(b"CreateNoopIsm",b"")),
           call(b"core.post_dispatch",(b"CreateNoopHook",b"")),
           core(b"CreateMailbox",num(2,5)+msg(3,ism)+msg(4,hook)),
           call(b"core.post_dispatch",(b"CreateMerkleTreeHook",msg(2,mailbox))),
           core(b"SetMailbox",msg(2,mailbox)+msg(5,merkle))]
    create=call(b"warp",(b"CreateSyntheticToken",msg(2,mailbox)))
    enroll=warp(b"EnrollRemoteRouter",msg(3,num(1,6)+msg(2,router)+msg(3,b"1000")))
    user=hashlib.new("ripemd160",hashlib.sha256(public(keys[0])).digest()).digest()
    packet=(bytes([3])+bytes(4)+(6).to_bytes(4)+bytes.fromhex(router[2:].decode())+(5).to_bytes(4)
            +bytes.fromhex(token[2:].decode())+user.rjust(32,b"\0")+(100).to_bytes(32))
    receive=msg(1,b"/hyperlane.core.v1.MsgProcessMessage")+msg(2,msg(1,mailbox)+msg(2,a)+msg(3,b"0x")+msg(4,b"0x"+packet.hex().encode()))
    def burn(n):
        return warp(b"RemoteTransfer",num(3,6)+msg(4,router)+msg(5,str(n).encode())+msg(6,hook)+msg(7,b"1000")+msg(8,msg(1,b"utia")+msg(2,b"1")))
    assign=warp(b"SetToken",msg(3,b)+msg(4,ism))
    unroll=warp(b"UnrollRemoteRouter",num(3,6),b)
    cases=[[tx(0,0,*setup)],[tx(0,1,create,enroll,assign)],[tx(0,2,receive)],
           [tx(0,3,burn(40))],[tx(0,4,burn(60))],[tx(0,5,assign)],
           [tx(1,0,unroll,unroll)],[tx(1,1,unroll)],[tx(1,2,unroll)],
           [tx(1,3,warp(b"SetToken",num(7,1),b))]]
    for h,txs in enumerate(cases,1):
        body=next(fields(records[2*h-1]))[1]
        reqs.extend([msg(20,b"".join(msg(1,t) for t in txs)+body),msg(11)])
        if h>=2:
            for method in (b"Token",b"BridgedSupply",b"RemoteRouters"):
                reqs.append(msg(6,msg(1,msg(1,token))+msg(2,b"/hyperlane.warp.v1.Query/"+method)))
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
    assert codes==[0]*5+[1,1,0,1,0]


if __name__=="__main__":
    for name in ("empty","v9-empty"):
        check(name)
