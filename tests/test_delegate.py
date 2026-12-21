"""Mixed delegation and bank messages against Rust staking and bank keepers."""
import json
import subprocess
import unittest
from protocol import fields, msg, num, frame, HERE
from test_bank import run, tx, send, A, B, block, balance, query
from test_bonded import bonded, OPERATOR, POOL


def delegate(addr,n):
    coin=msg(1,b"utia")+msg(2,str(n).encode())
    body=msg(1,addr)+msg(2,OPERATOR.encode())+msg(3,coin)
    return msg(1,b"/cosmos.staking.v1beta1.MsgDelegate")+msg(2,body)


def batch(seq,*messages):
    fee=msg(1,msg(1,b"utia")+msg(2,b"3"))+num(2,200000)
    return tx(*messages)+msg(2,msg(1,num(3,seq))+msg(2,fee))


class Delegate(unittest.TestCase):
    def test_atomic(self):
        bad=batch(7,delegate(A,2000000),send(A,B,10**15))
        good=batch(8,send(A,B,1),delegate(A,1250000),delegate(A,750000))
        items=[bonded(),block(1,bad,good),msg(11),query(A),query(B),query(POOL.encode())]
        replies=run(items)
        result=list(fields(replies[1][1]))
        self.assertEqual([dict(fields(v)).get(1,0) for k,v in result if k==2],[5,0])
        self.assertEqual([dict(fields(v))[2] for k,v in result if k==3],[7])
        self.assertEqual([balance(v) for k,v in replies if k==7],[10**12-2000007,1,7000000])

    def test_overspend(self):
        items=[bonded(),block(1,batch(7,delegate(A,10**12))),msg(11),query(POOL.encode())]
        replies=run(items)
        self.assertEqual(balance(replies[-1][1]),5000000)
        self.assertNotIn(3,dict(fields(replies[1][1])))


def differential(shares):
    data=dict(fields(dict(fields(bonded()))[5]))
    app=json.loads(data[5])
    app["staking"]["validators"][0]["delegator_shares"]=shares
    app["staking"]["delegations"][0]["shares"]=shares
    items=[msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))]
    for h in range(1,51):
        seq=7+(h-1)*2
        ok=batch(seq,delegate(A,h*45001),send(A,B,250000),delegate(A,19))
        bad=batch(seq+1,delegate(A,3000000),send(A,B,10**15))
        others=[] if h==1 else [batch(h-2,delegate(B,h*1000))]
        items.extend([block(h,ok,bad,*others),msg(11)])
    rust=subprocess.check_output([HERE.parent/"target/bank_oracle"],input=b"".join(map(frame,items)))
    actual=[dict(fields(v))[5] for k,v in run(items) if k==21]
    assert len(rust)==32*50 and len(actual)==50
    for i,root in enumerate(actual):
        assert root==rust[i*32:i*32+32],(i+1,root.hex(),rust[i*32:i*32+32].hex())


if __name__=="__main__":
    differential("5000000")
    differential("7012345.123456789123456789")
    print("Matched 100 commits with mixed bank and staking messages")
