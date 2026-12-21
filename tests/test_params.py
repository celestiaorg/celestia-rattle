"""Compare genesis-derived keeper state with the live ABCI query service."""
import json
import os
from pathlib import Path
import unittest
from protocol import fields, msg, num, frame, oracle, frames
from test import cli
from test_bank import genesis, block, run

PATHS = [b"/celestia.minfee.v1.Query/Params",
         b"/celestia.minfee.v1.Query/NetworkMinGasPrice",
         b"/cosmos.consensus.v1.Query/Params",
         b"/celestia.blob.v1.Query/Params"]


def init(size="64",price="0.0000025"):
    data = dict(fields(dict(fields(genesis()))[5]))
    app = json.loads(data[5])
    app["blob"] = {"params":{"gas_per_blob_byte":9,"gov_max_square_size":size}}
    app["minfee"] = {"network_min_gas_price":"1","params":{"network_min_gas_price":price}}
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(3,msg(4,num(1,10)))+
               msg(5,json.dumps(app).encode())+num(6,1))


class Params(unittest.TestCase):
    def test_committed(self):
        items = [init(),block(1),msg(11),block(2),msg(11)]
        items += [msg(6,msg(2,path)+num(3,1)) for path in PATHS]
        replies = run(items)
        price = msg(1,b"2500000000000")
        self.assertEqual([dict(fields(v))[7] for k,v in replies if k==7],
                         [msg(1,price),price,msg(1,msg(4,num(1,10))),msg(1,num(1,9)+num(2,64))])

    def test_bad_parameters(self):
        for req in [init("0"),init("3"),init("1024"),init(price="1.0000000000000000001")]:
            self.assertEqual([k for k,_ in run([req,init()])],[1,6])


if __name__=="__main__":
    path = Path(os.getenv("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/devnet/empty/abci.rec"
    requests = []
    probes = []
    height = 0
    for req,_,_ in oracle(path.read_bytes(),True):
        requests.append(req)
        if next(fields(req))[0]==11:
            height += 1
            if height in (1,2,10,20):
                for route in PATHS:
                    probe=msg(6,msg(2,route)+num(3,height))
                    probes.append(probe)
                    requests.append(probe)
    inputs=[]
    expected=[]
    for req,answer,delta in oracle(b"".join(map(frame,requests))):
        k=next(fields(req))[0]
        if req in probes:
            expected.append(answer)
            continue
        if k==20:
            pending=len(inputs)
        if k==11:
            inputs[pending]=(inputs[pending][0],delta)
        inputs.append((req,b""))
    inputs.extend((req,b"") for req in probes)
    raw=b"".join(frame(req)+frame(delta) for req,delta in inputs)
    actual=list(frames(cli("abci-replay",data=raw)))[-len(expected):]
    assert len(actual)==len(expected)==16
    for p,a,b in zip(probes,actual,expected):
        assert a==b,(p,a,b)
    print("Matched 16 historical parameter responses")
