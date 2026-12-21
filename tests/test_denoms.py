"""Bank genesis, denomination queries and multi-coin sends."""
import json
import subprocess
import unittest
from protocol import fields, msg, num, frame, HERE
from test_auth import initial
from test_bank import A, B, balance, block, run
from test_params import compare

PATH = b"/cosmos.bank.v1beta1.Query/"


def start(extra=100, source=None):
    data = dict(fields(dict(fields(source or initial()))[5]))
    app = json.loads(data[5])
    bank = app["bank"]
    bank["balances"][0]["coins"].insert(0, {"denom":"uatom","amount":"100"})
    bank["supply"].insert(0, {"denom":"uatom","amount":str(extra)})
    return msg(5, msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


def query(addr, denom):
    return msg(6,msg(1,msg(1,addr)+msg(2,denom))+msg(2,PATH+b"Balance"))


def send(seq, *coins):
    body = msg(1,A)+msg(2,B)
    for denom,n in coins:
        body += msg(3,msg(1,denom)+msg(2,str(n).encode()))
    any_msg = msg(1,b"/cosmos.bank.v1beta1.MsgSend")+msg(2,body)
    info = msg(1,num(3,seq))+msg(2,num(2,200000))
    return msg(1,msg(1,any_msg))+msg(2,info)


def scenario():
    return [start(),block(1,send(7,(b"uatom",10),(b"utia",20))),msg(11),
            block(2,send(8,(b"uatom",80),(b"utia",10**15))),msg(11),
            block(3,send(9,(b"uatom",90),(b"utia",30))),msg(11)]


def differential():
    from test_events import results
    items = scenario()
    reference = subprocess.check_output([HERE.parent/"target/bank_oracle"],
                                        input=b"".join(map(frame,items)))
    hashes = [dict(fields(v))[5] for k,v in run(items) if k==21]
    assert len(hashes)==3 and b"".join(hashes)==reference
    expected,actual = results(items)
    assert len(expected)==len(actual)==3
    for want,got in zip(expected,actual):
        assert list(fields(want))==[(k,v) for k,v in fields(got) if k in (2,7)],(want,got)


class Denominations(unittest.TestCase):
    def test_supply(self):
        self.assertEqual(run([start(99)])[0][0], 1)
        items = [start(),block(1),msg(11),query(A,b"uatom"),query(B,b"uatom")]
        self.assertEqual([balance(v) for k,v in run(items) if k==7], [100,0])


    def test_rollback(self):
        items = scenario()+[query(B,b"uatom"),query(B,b"utia")]
        self.assertEqual([balance(v) for k,v in run(items) if k==7],[100,50])

    def test_coin_order(self):
        for second in [b"uatom", b"atom"]:
            bad = send(7,(b"uatom",5),(second,2))
            items = [start(),block(1,bad),msg(11),query(A,b"uatom")]
            self.assertEqual(balance(run(items)[-1][1]),100)

    def test_other_denomination_locked(self):
        from test_vesting import genesis, TYPES
        data = dict(fields(dict(fields(genesis(TYPES[1])))[5]))
        app = json.loads(data[5])
        vesting = app["auth"]["accounts"][0]["base_vesting_account"]
        vesting["original_vesting"].insert(0,{"denom":"uatom","amount":"75"})
        source = msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode()))
        items = [start(source=source),block(1,send(7,(b"uatom",26)),send(8,(b"uatom",25))),
                 msg(11),query(B,b"uatom")]
        self.assertEqual(balance(run(items)[-1][1]),25)


if __name__ == "__main__":
    differential()
    print("Matched three multi-coin transfer commitments and router results")
    compare([(PATH+b"Params",b""), (PATH+b"DenomMetadata",msg(1,b"utia")),
             (PATH+b"SupplyOf",msg(1,b"utia")),
             (PATH+b"Balance",msg(1,A)+msg(2,b"utia"))])
    print("Matched 16 historical bank query responses")
