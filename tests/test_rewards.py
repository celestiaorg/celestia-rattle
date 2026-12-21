"""Live distribution hooks with delegation, rollback and delayed rewards."""
import json
import subprocess
from protocol import fields, frame, HERE, msg, num
from test_bank import A,B,block,run,send
from test_delegate import delegate, batch
from test_unbond import withdraw
from test_downtime import start, ADDR


def initial():
    data = dict(fields(dict(fields(start()))[5]))
    app = json.loads(data[5])
    del app["slashing"]
    app["distribution"] = {
        "fee_pool":{"community_pool":[]},
        "params":{"community_tax":"0.02","base_proposer_reward":"0",
                  "bonus_proposer_reward":"0","withdraw_addr_enabled":True}}
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


def scenario():
    items = [initial()]
    for h in range(1,13):
        txs = {
            1:[batch(7,send(A,B,5000000))],
            3:[batch(8,delegate(A,500000))],
            4:[batch(0,delegate(B,1500000))],
            5:[batch(9,withdraw(A,20000),send(A,B,10**15))],
            6:[batch(10,withdraw(A,100000),delegate(A,50000))],
            7:[batch(1,withdraw(B,100000))],
        }.get(h,[])
        body = dict(fields(block(h,*txs)))[20]
        if h>1:
            vote = msg(1,msg(1,ADDR)+num(3,5))+num(3,2)
            body += msg(2,msg(2,vote))
        items.extend([msg(20,body),msg(11)])
    return items


def compare(items):
    rust = subprocess.check_output([HERE.parent/"target/bank_oracle"],
                                   input=b"".join(map(frame,items)))
    actual = [dict(fields(v))[5] for k,v in run(items) if k==21]
    assert len(rust)==32*len(actual) and len(actual)==len(items)//2
    from test_events import results
    expected,actual_results=results(items)
    assert len(expected)==len(actual_results)
    for i,(want,got) in enumerate(zip(expected,actual_results)):
        assert list(fields(want))==[(k,v) for k,v in fields(got) if k in (2,7)],(i,want,got)
    for i,root in enumerate(actual):
        assert root==rust[i*32:i*32+32],(i+1,root.hex(),rust[i*32:i*32+32].hex())


if __name__=="__main__":
    items=scenario()
    compare(items)
    delegator=bytes.fromhex("84ebd1bdf6aae651dcea9ccc60487daae83e87cd")
    k=b"\x0a\x14"+delegator+delegator
    probe=msg(6,msg(1,k)+msg(2,b"/store/distribution/key"))
    value=dict(fields(run(items+[probe])[-1][1]))[7]
    assert int(dict(fields(dict(fields(value))[1]))[2])>0
    print("Matched 12 standalone commitments with distribution and staking hooks")
