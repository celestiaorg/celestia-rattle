"""Delegated vesting, free amounts and spendable balances."""
import json
import subprocess
import unittest
from protocol import fields, msg, num, frame, HERE
from test_bank import A, B, block, balance, query, run, send
from test_delegate import delegate, batch
from test_unbond import genesis, withdraw
from test_vesting import TYPES, genesis as vesting_genesis


def start(kind):
    data=dict(fields(dict(fields(genesis()))[5]))
    app=json.loads(data[5])
    source=dict(fields(dict(fields(vesting_genesis(kind)))[5]))
    app["auth"]=json.loads(source[5])["auth"]
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


class DelegatedVesting(unittest.TestCase):
    def test_send_after_delegation(self):
        # Delegating 500 locked coins leaves the free balance unchanged.
        n=10**12-1001-3
        for excess in (0,1):
            tx=batch(7,delegate(A,500),send(A,B,n+excess))
            replies=run([start(TYPES[3]),block(1,tx),msg(11),query(B)])
            self.assertEqual(balance(replies[-1][1]),0 if excess else n)

    def test_payout_relocks(self):
        items=[start(TYPES[3]),block(1,batch(7,delegate(A,1200))),msg(11),
               block(2,batch(8,withdraw(A,500))),msg(11)]
        for h in range(3,6):
            items.extend([block(h),msg(11)])
        items.extend([block(6,batch(9,send(A,B,10**12-1001-9))),msg(11),query(A)])
        self.assertEqual(balance(run(items)[-1][1]),301)


if __name__=="__main__":
    for kind in TYPES:
        items=[start(kind)]
        for h in range(1,13):
            m=delegate(A,1200) if h==1 else withdraw(A,500) if h==2 else send(A,B,20)
            items.extend([block(h,batch(6+h,m)),msg(11)])
        rust=subprocess.check_output([HERE.parent/"target/bank_oracle"],input=b"".join(map(frame,items)))
        actual=[dict(fields(v))[5] for k,v in run(items) if k==21]
        assert len(rust)==32*12 and len(actual)==12
        for i,root in enumerate(actual):
            assert root==rust[i*32:i*32+32],(kind,i+1,root.hex(),rust[i*32:i*32+32].hex())
    print("Matched 48 SDK commitments across vesting delegation and payout")
