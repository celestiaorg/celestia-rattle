"""Fee ceilings, node policy, gas wanted and priority in trusted CheckTx."""
import json
import subprocess
import unittest
from protocol import fields, msg, num, HERE
from test_auth import initial, payment
from test_bank import A, B, block, run, query, balance


def genesis(price):
    data = dict(fields(dict(fields(initial()))[5]))
    app = json.loads(data[5])
    app["minfee"] = {"params":{"network_min_gas_price":price}}
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


def check(tx):
    return msg(8,msg(1,tx))


class Fees(unittest.TestCase):
    def test_network_and_node(self):
        low=payment(A,B,1,7,1,1001)
        enough=payment(A,B,1,7,2,1001)
        answers=run([genesis("0.001"),check(enough),block(1,low,enough),msg(11),query(A)])
        self.assertEqual(dict(fields(answers[1][1]))[1],13)
        codes=[dict(fields(v)).get(1,0) for k,v in fields(answers[2][1]) if k==2]
        self.assertEqual(codes,[13,0])
        self.assertEqual(balance(answers[-1][1]),10**12-3)

    def test_zero_gas(self):
        replies=run([genesis("0"),check(payment(A,B,1,7,1,0))])
        self.assertEqual(dict(fields(replies[1][1]))[1],41)

    def test_check_reservations(self):
        first=payment(A,B,1,7,10**12,250)
        second=payment(A,B,1,8,1,250)
        answers=run([genesis("0"),check(first),check(second),block(1),msg(11),check(first)])
        self.assertEqual([dict(fields(v)).get(1,0) for k,v in answers if k==9],[0,5,0])


if __name__=="__main__":
    prices=["0","0.000001","0.004","0.004000000000000001","0.1","1.314159265358979323"]
    cases=[(p,g) for p in prices for g in (1,249,250,251,1000,50001,200000,9999999)]
    raw="".join(f"{p} {g}\n" for p,g in cases).encode()
    ref=subprocess.check_output([HERE.parent/"target/fee_oracle"],input=raw).splitlines()
    assert len(ref)==len(cases)
    for (price,gas),line in zip(cases,ref):
        fee,priority=map(int,line.split())
        requests=[genesis(price),check(payment(A,B,1,7,fee-1,gas)),check(payment(A,B,1,7,fee,gas))]
        failed,success=[dict(fields(v)) for k,v in run(requests) if k==9]
        assert failed[1]==13,(price,gas,failed)
        assert success[5]==gas and success[16]==priority and success[17]==7
        assert success[15].hex()=="84ebd1bdf6aae651dcea9ccc60487daae83e87cd"
    print(f"Matched {len(cases)} Rust SDK fee ceilings and transaction priorities")
