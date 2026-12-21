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


def penalty():
    from test_bonded import OPERATOR
    original = scenario("1.0")
    requests = original[:17]
    data = dict(fields(dict(fields(requests[0]))[5]))
    app = json.loads(data[5])
    app["slashing"]["params"]["slash_fraction_downtime"]="0.02"
    app["staking"]["params"]["unbonding_time"]="6s"
    data[5]=json.dumps(app).encode()
    requests[0]=msg(5,encode(data.items()))
    probes=[]
    staking=b"/cosmos.staking.v1beta1.Query/"
    for h in (4,5,6,8):
        for path,body in ROUTES+[(staking+b"Validator",msg(1,OPERATOR.encode())),
                                  (staking+b"Pool",b""),
                                  (b"/cosmos.bank.v1beta1.Query/SupplyOf",msg(1,b"utia"))]:
            probes.append(msg(6,msg(1,body)+msg(2,path)+num(3,h)))
        for k in (b"\x37",b"\x38"+(1).to_bytes(8,"big"),b"\x39"+(1).to_bytes(8,"big")):
            probes.append(msg(6,msg(1,k)+msg(2,b"/store/staking/key")+num(3,h)))
    live=[]
    for i,req in enumerate(requests):
        live.append(req)
        if i and i%2==0:
            live.extend(p for p in probes if dict(fields(dict(fields(p))[6]))[3]==i//2)
    reference=oracle(b"".join(map(frame,live)))
    reference.sort(key=lambda row:next(fields(row[0]))[0]==6)
    staged = []
    for req,_,delta in reference[:len(requests)]:
        if next(fields(req))[0]==11:
            staged[-1]=(staged[-1][0],delta)
        staged.append((req,b""))
    raw=b"".join(frame(r)+frame(d) for r,d in staged)
    replay=list(frames(cli("abci-replay",data=raw)))
    assert len(replay)==len(requests)
    for i in range(1,len(requests),2):
        def root(response):
            return dict(fields(dict(fields(response))[21]))[5]
        assert root(replay[i])==root(reference[i][1]),i
    replies=run([subset(requests[0])]+requests[1:]+probes)
    assert len(replies)==len(reference)==len(requests)+len(probes)
    for i,((k,v),(req,resp,_)) in enumerate(zip(replies,reference)):
        kind,body=next(fields(resp))
        assert kind==k and k!=1,(i,k,kind,body[:100],v[:100])
        if k==21:
            assert [val for tag,val in fields(body) if tag==3]==[val for tag,val in fields(v) if tag==3]
        if k==7:
            assert not dict(fields(body)).get(1) and v==body,(i,req,v[-120:],body[-120:])
    validators=[dict(fields(dict(fields(dict(fields(v))[7]))[1])) for (k,v),req in zip(replies[len(requests):],probes) if b"Query/Validator" in req]
    assert [record[4] for record in validators]==[3,2,2,1]
    assert validators[-1][5]==b"4900000000"


if __name__=="__main__":
    compare(ROUTES)
    differential()
    penalty()
    print("Matched 40 queries and 28 block hashes across vote windows and downtime slashing")
