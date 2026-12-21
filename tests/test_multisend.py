"""Single input, multiple sorted coin lists, repeated addresses and rollback."""
import unittest
from protocol import msg,fields
from test_bank import A,B,block,balance,run
from test_delegate import batch
from test_denoms import start,query
from test_rewards import compare


def row(addr,atom,tia):
    coins=b""
    for denom,value in [(b"uatom",atom),(b"utia",tia)]:
        if value:
            coins+=msg(2,msg(1,denom)+msg(2,str(value).encode()))
    return msg(1,addr)+coins


def multi(sender,atoms=0,total=100,repeat=False):
    source=msg(1,row(sender,atoms,total))
    outputs=[row(B,atoms,70),row(sender,0,10),row(B,0,20)]
    body=source*(2 if repeat else 1)+b"".join(msg(2,o) for o in outputs)
    return msg(1,b"/cosmos.bank.v1beta1.MsgMultiSend")+msg(2,body)


def scenario():
    return [start(),block(1,batch(7,multi(A,50))),msg(11),
            block(2,batch(8,multi(A,25),multi(A,25,99))),msg(11),
            block(3,batch(9,multi(A,50))),msg(11)]


class MultiSend(unittest.TestCase):
    def test_conservation(self):
        items=scenario()+[query(B,b"uatom"),query(B,b"utia")]
        replies=run(items)
        self.assertEqual([balance(v) for k,v in replies if k==7],[100,180])
        self.assertEqual([dict(fields(r)).get(1,0)==0 for k,v in replies if k==21
                          for tag,r in fields(v) if tag==2],[True,False,True])

    def test_invalid(self):
        for bad in [multi(A,repeat=True),multi(A,101),multi(A,total=101)]:
            items=[start(),block(1,batch(7,bad)),msg(11),query(B,b"utia")]
            self.assertEqual(balance(run(items)[-1][1]),0)


if __name__=="__main__":
    compare(scenario())
    print("Matched three multi-send commitments and router results")
