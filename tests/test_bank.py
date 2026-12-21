"""Trusted MsgSend simulation. No signatures, fees, or ante handling."""
import json
import subprocess
import unittest
from protocol import frame, fields, frames, msg, num, HERE
from test import cli

A = b"celestia1sn4ar00k4tn9rh82nnxxqjra4t5rap7dpf5mmr"
B = b"celestia1f77pm2009kc6yxjsv2jmn5cw6r9e2ty6sl3vwp"


def genesis(amount=10**12, supply=None):
    coin = {"amount":str(amount), "denom":"utia"}
    initial = {"bank":{"balances":[{"address":A.decode(),"coins":[coin]}],
                       "params":{"default_send_enabled":True,"send_enabled":[]},
                       "supply":[{"amount":str(amount if supply is None else supply),"denom":"utia"}]},
               "mint":{"bond_denom":"utia"}}
    return msg(5,msg(1,num(1,100))+msg(2,b"bank-test")+msg(5,json.dumps(initial).encode())+num(6,1))


def send(a,b,n):
    coin = msg(1,b"utia")+msg(2,str(n).encode())
    value = msg(1,a)+msg(2,b)+msg(3,coin)
    return msg(1,b"/cosmos.bank.v1beta1.MsgSend")+msg(2,value)


def tx(*messages):
    return msg(1,b"".join(msg(1,m) for m in messages))


def block(h,*txs):
    return msg(20,b"".join(msg(1,t) for t in txs)+num(5,h)+msg(6,num(1,100+5*h)))


def query(addr,height=0):
    path = b"/cosmos.bank.v1beta1.Query/"
    request = msg(1,b"utia") if addr is None else msg(1,addr)+msg(2,b"utia")
    return msg(6,msg(1,request)+msg(2,path+(b"SupplyOf" if addr is None else b"Balance"))+num(3,height))


def run(items):
    raw = b"".join(frame(x) for x in items)
    replies = [next(fields(r)) for r in frames(cli("abci-sim",data=raw))]
    if len(replies)!=len(items):
        raise AssertionError(replies)
    return replies


def balance(body):
    result = dict(fields(body))[7]
    coin = dict(fields(result))[1]
    return int(dict(fields(coin))[2])


class Bank(unittest.TestCase):
    def test_atomicity(self):
        valid = tx(send(A,B,30))
        failure = tx(send(A,B,10),send(B,A,50))
        items = [genesis(100),block(1,valid,failure),msg(11),query(A),query(B),
                 block(2,tx(send(B,A,30))),query(A),msg(11),query(A),query(B),query(A,1)]
        replies = run(items)
        self.assertEqual([i for i,_ in replies],[6,21,12,7,7,21,7,12,7,7,7])
        results = [dict(fields(v)).get(1,0) for k,v in fields(replies[1][1]) if k==2]
        self.assertEqual(results,[0,5])
        self.assertEqual([balance(v) for k,v in replies if k==7],[70,30,70,100,0,70])

    def test_genesis_supply(self):
        self.assertEqual(run([genesis(10,11)])[0][0],1)

    def test_mint(self):
        replies=run([genesis(),block(1),msg(11),block(2),msg(11),query(None)])
        self.assertEqual(balance(replies[-1][1]),10**12+4230)

    def test_proposals_do_not_mutate(self):
        first=tx(send(A,B,60))
        proposal=msg(16,num(1,1000)+msg(2,first)*2+num(5,1))
        replies=run([genesis(100),proposal,proposal,block(1),msg(11),query(A)])
        self.assertEqual(replies[1],replies[2])
        self.assertEqual([v for k,v in fields(replies[1][1]) if k==1],[first])
        self.assertEqual(balance(replies[-1][1]),100)


def differential():
    items=[genesis()]
    for h in range(1,51):
        items.extend([block(h,tx(send(A,B,17*h)),tx(send(B,A,h)),
                            tx(send(A,B,1),send(B,A,10**14))),msg(11)])
    rust=subprocess.check_output([HERE.parent/"target/bank_oracle"],input=b"".join(frame(x) for x in items))
    actual=[dict(fields(v))[5] for k,v in run(items) if k==21]
    assert len(rust)==32*50 and len(actual)==50
    for i,root in enumerate(actual):
        assert root==rust[i*32:i*32+32],(i+1,root.hex(),rust[i*32:i*32+32].hex())
    print("Matched 50 independent bank and mint multistore commitments")


if __name__=="__main__":
    differential()
