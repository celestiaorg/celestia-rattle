"""Compare signing windows using ABCI commit votes and live SDK queries."""
import json
import os
from pathlib import Path
from protocol import fields, msg, num, frame, oracle, frames
from test import cli
from test_bank import A, balance, query, run
from test_params import compare

CONS = b"celestiavalcons130ac546luk0yh33fteucdqpzxy575z02jyus7k"
PREFIX = b"/cosmos.slashing.v1beta1.Query/"
ROUTES = [(PREFIX+b"Params", b""), (PREFIX+b"SigningInfo", msg(1,CONS))]


def encode(pairs):
    return b"".join(num(k,v) if isinstance(v,int) else msg(k,v) for k,v in pairs)


def scenario(minimum):
    path = Path(os.getenv("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/devnet/empty/abci.rec"
    requests = []
    for req,_,_ in oracle(path.read_bytes(), True):
        kind,body = next(fields(req))
        if kind==5:
            data = dict(fields(body))
            app = json.loads(data[5])
            params = app["slashing"]["params"]
            params.update(signed_blocks_window="4", min_signed_per_window=minimum)
            data[5] = json.dumps(app).encode()
            requests.append(msg(5,encode(data.items())))
        elif kind==20:
            height = dict(fields(body))[5]
            if height in (2,3,5,10,11):
                def absent(commit):
                    return encode((k,msg(1,dict(fields(v))[1])+num(3,1) if k==2 else v)
                                  for k,v in fields(commit))
                body = encode((k,absent(v) if k==2 else v) for k,v in fields(body))
            requests.append(msg(20,body))
        elif kind==11:
            requests.append(req)
    return requests


def subset(req):
    data = dict(fields(dict(fields(req))[5]))
    app = json.loads(data[5])
    data[5] = json.dumps({k:app[k] for k in
                          ("auth","bank","mint","staking","genutil","slashing")}).encode()
    return msg(5,encode(data.items()))


def differential():
    requests = scenario("0.0")
    inputs = []
    expected = []
    for req,answer,delta in oracle(b"".join(map(frame,requests))):
        if next(fields(req))[0]==11:
            inputs[-1] = (inputs[-1][0],delta)
        inputs.append((req,b""))
        expected.append(answer)
    raw = b"".join(frame(req)+frame(delta) for req,delta in inputs)
    actual = list(frames(cli("abci-replay",data=raw)))
    assert len(actual)==len(expected)==41
    for i,(want,got) in enumerate(zip(expected,actual)):
        if i%2:
            assert dict(fields(dict(fields(want))[21]))[5]==dict(fields(dict(fields(got))[21]))[5],i
    probes = [msg(6,msg(1,ROUTES[1][1])+msg(2,ROUTES[1][0])+num(3,h)) for h in range(1,21)]
    replies = run([subset(requests[0])]+requests[1:]+probes+[query(A,1)])
    assert [k for k,_ in replies[:41]]==[6]+[21,12]*20
    assert balance(replies[-1][1])==994999500000
    for h,(kind,body) in enumerate(replies[41:-1],1):
        assert kind==7,(kind,body)
        record = dict(fields(dict(fields(dict(fields(body))[7]))[1]))
        assert record.get(3,0)==h-1
        assert record.get(6,0)==sum(h-4<x<=h for x in (2,3,5,10,11))
    # Standalone execution must refuse a penalty it cannot yet apply.
    strict = scenario("1.0")
    replies = run([subset(strict[0])]+strict[1:10])
    assert replies[-1][0]==1 and b"downtime" in replies[-1][1],replies[-1]


if __name__=="__main__":
    compare(ROUTES)
    differential()
    print("Matched eight slashing queries and 20 block hashes with a four-vote window")
