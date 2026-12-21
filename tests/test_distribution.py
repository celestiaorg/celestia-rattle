"""Compare fee allocation and reward periods against the Rust ABCI app."""
import json
from protocol import fields, frame, msg, num, oracle
from test_bank import A, run
from test_bonded import OPERATOR
from test_params import compare
from test_slashing import encode, scenario

PATH = b"/cosmos.distribution.v1beta1.Query/"
ROUTES = [(PATH+b"Params",b""), (PATH+b"CommunityPool",b""),
          (PATH+b"ValidatorCommission",msg(1,OPERATOR.encode())),
          (PATH+b"ValidatorOutstandingRewards",msg(1,OPERATOR.encode())),
          (PATH+b"DelegatorWithdrawAddress",msg(1,A))]


def standalone(slash):
    original = scenario("1.0" if slash else "0.0")[:17]
    data = dict(fields(dict(fields(original[0]))[5]))
    app = json.loads(data[5])
    app["slashing"]["params"]["slash_fraction_downtime"] = "0.02"
    data[5] = json.dumps(app).encode()
    original[0] = msg(5,encode(data.items()))
    modules = ("auth","bank","mint","staking","slashing","genutil","distribution")
    data[5] = json.dumps({k:app[k] for k in modules}).encode()
    init = msg(5,encode(data.items()))
    live = []
    probes = []
    for i,req in enumerate(original):
        live.append(req)
        if i==0 or i%2:
            continue
        height = i//2
        prefix = bytes.fromhex("1484ebd1bdf6aae651dcea9ccc60487daae83e87cd")
        event = b"\x08"+prefix+(5).to_bytes(8,"big")+(2).to_bytes(8,"big")
        keys = [b"\x01",b"\x06"+prefix,event]
        keys += [b"\x05"+prefix+n.to_bytes(8,"little") for n in (1,2)]
        routes = ROUTES+[(b"/store/distribution/key",k) for k in keys]
        for path,body in routes:
            probe = msg(6,msg(1,body)+msg(2,path)+num(3,height))
            probes.append(probe)
            live.append(probe)
    expected = [answer for req,answer,_ in oracle(b"".join(map(frame,live)))
                if next(fields(req))[0]==6]
    replies = run([init]+original[1:]+probes)
    assert [k for k,v in replies[:17]]==[6]+[21,12]*8
    assert len(expected)==len(probes)==80
    for probe,want,(k,v) in zip(probes,expected,replies[17:]):
        assert k==7 and msg(k,v)==want and not dict(fields(v)).get(1),(probe,want,v)


if __name__=="__main__":
    compare(ROUTES)
    compare([(PATH+b"CommunityPool",b"")],"v9-exec",(11,12,13,14))
    standalone(False)
    standalone(True)
    print("Matched 24 replay queries and 160 standalone distribution responses")
