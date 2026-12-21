"""Check unbonding queues, rollbacks, completion and truncation."""
import json
import subprocess
import unittest
from protocol import fields, msg, num, frame, HERE
from test_bank import run, A, B, block, balance, query, send
from test_bonded import bonded, POOL, OPERATOR
from test_delegate import delegate, batch

WAITING=b"celestia1tygms3xhhs3yv487phx3dw4a95jn7t7ls3yw4w"


def genesis(shares="5000000"):
    data=dict(fields(dict(fields(bonded()))[5]))
    app=json.loads(data[5])
    stake=app["staking"]
    stake["params"].update({"unbonding_time":"15s","max_entries":2})
    stake["validators"][0]["delegator_shares"]=shares
    stake["delegations"][0]["shares"]=shares
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


def withdraw(addr,n):
    return msg(1,b"/cosmos.staking.v1beta1.MsgUndelegate")+msg(2,dict(fields(delegate(addr,n)))[2])


class Unbond(unittest.TestCase):
    def test_locked_until_maturity(self):
        tx=batch(7,withdraw(A,400000),withdraw(A,600000))
        bad=batch(8,withdraw(A,20000),send(A,B,10**15))
        lookup=msg(6,msg(1,msg(1,A)+msg(2,OPERATOR.encode()))+
                   msg(2,b"/cosmos.staking.v1beta1.Query/UnbondingDelegation"))
        items=[genesis(),block(1,tx,bad),msg(11),query(POOL.encode()),query(WAITING),lookup]
        for h in range(2,5):
            items.extend([block(h),msg(11),query(WAITING),query(A)])
        replies=run(items)
        self.assertEqual([balance(v) for k,v in replies if k==7 and v!=replies[5][1]],
                         [4000000,1000000,1000000,10**12-6,1000000,10**12-6,0,10**12-6+1000000])
        ubd=dict(fields(dict(fields(replies[5][1]))[7]))[1]
        entries=[dict(fields(v)) for k,v in fields(ubd) if k==3]
        self.assertEqual(len(entries),1)
        self.assertEqual(entries[0][4],b"1000000")
        self.assertEqual(entries[0][5],1)


def differential(shares,epoch=100):
    items=[genesis(shares)]
    for h in range(1,31):
        seq=7+2*(h-1)
        ok=batch(seq,withdraw(A,h*333),withdraw(A,12)) if h%5==1 else batch(seq,withdraw(A,8765))
        second=batch(seq+1,delegate(A,5000)) if h%2==0 else batch(seq+1,withdraw(A,300),send(A,B,10**15))
        items.extend([block(h,ok,second),msg(11)])
    for h in range(31,35):
        items.extend([block(h),msg(11)])
    # Include leap-day rollover and nanosecond-resolution queue keys.
    if epoch!=100:
        data=dict(fields(dict(fields(items[0]))[5]))
        items[0]=msg(5,msg(1,num(1,epoch))+msg(2,data[2])+msg(5,data[5])+num(6,1))
        for i in range(1,len(items),2):
            h=(i+1)//2
            body=dict(fields(items[i]))[20]
            items[i]=msg(20,b"".join(msg(1,v) for k,v in fields(body) if k==1)+num(5,h)+
                          msg(6,num(1,epoch+5*h)+num(2,123456789)))
    rust=subprocess.check_output([HERE.parent/"target/bank_oracle"],input=b"".join(map(frame,items)))
    actual=[dict(fields(v))[5] for k,v in run(items) if k==21]
    assert len(rust)==32*34 and len(actual)==34
    for i,root in enumerate(actual):
        assert root==rust[i*32:i*32+32],(i+1,root.hex(),rust[i*32:i*32+32].hex())


if __name__=="__main__":
    differential("5000000")
    differential("7012345.123456789123456789",1709164780)
    print("Matched 68 SDK commitments with unbonding and matured payouts")
