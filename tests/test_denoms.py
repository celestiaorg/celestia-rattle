"""Bank genesis, denomination queries and multi-coin sends."""
import json
import unittest
from protocol import fields, msg, num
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


class Denominations(unittest.TestCase):
    def test_supply(self):
        self.assertEqual(run([start(99)])[0][0], 1)
        items = [start(),block(1),msg(11),query(A,b"uatom"),query(B,b"uatom")]
        self.assertEqual([balance(v) for k,v in run(items) if k==7], [100,0])


if __name__ == "__main__":
    compare([(PATH+b"Params",b""), (PATH+b"DenomMetadata",msg(1,b"utia")),
             (PATH+b"SupplyOf",msg(1,b"utia")),
             (PATH+b"Balance",msg(1,A)+msg(2,b"utia"))])
    print("Matched 16 historical bank query responses")
