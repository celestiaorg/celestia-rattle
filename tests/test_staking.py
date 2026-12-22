"""Validator election, stable ordering, power rounding and rollback."""
import hashlib
import json
import unittest
from protocol import fields, frame, frames, msg, num
from test import cli
from test_proof import batch


def start(maximum,history=0):
    app={"staking":{"params":{"max_validators":maximum,"historical_entries":history},"validators":[]},"genutil":{"gen_txs":[]}}
    return msg(5,msg(5,json.dumps(app).encode()))


def key(i):
    return bytes([i])*32


def record(i,tokens,jailed=False):
    any_key=msg(1,b"/cosmos.crypto.ed25519.PubKey")+msg(2,msg(1,key(i)))
    value=msg(2,any_key)+num(3,int(jailed))+msg(5,str(tokens).encode())
    return b"\x21\x14"+bytes([i])*20,value


def update(i,power):
    return msg(1,msg(1,key(i)))+(num(2,power) if power else b"")


def run(items):
    raw=b"".join(frame(q)+frame(d) for q,d in items)
    return [next(fields(r)) for r in frames(cli("abci-replay",data=raw))]


class Staking(unittest.TestCase):
    def test_selection_and_removal(self):
        def block(height,*changes):
            return msg(20,num(5,height)),batch(b"staking",changes)
        commit=msg(11),b""
        first=block(1,record(1,2000001),record(2,2999999),record(3,2000000))
        second=block(2,record(1,2000001,True),record(2,2000000),record(3,3000000))
        third=block(3,record(2,999999),record(3,3000000,True))
        broken=(second[0],second[1]+b"\x01")
        replies=run([(start(2),b""),first,commit,broken,second,commit,third,commit])
        self.assertEqual([k for k,v in replies],[6,21,12,1,21,12,21,12])
        updates=[[v for i,v in fields(body) if i==3] for k,body in replies if k==21]
        self.assertEqual(updates,[[update(1,2),update(2,2)],[update(3,3),update(1,0)],
                                  [update(2,0),update(3,0)]])
        clean=run([(start(2),b""),first,commit,second,commit,third,commit])
        self.assertEqual(replies[:3]+replies[4:],clean)

    def test_history(self):
        def query(h,at=0):
            path=b"/cosmos.staking.v1beta1.Query/HistoricalInfo"
            return msg(6,msg(1,num(1,h))+msg(2,path)+num(3,at)),b""
        items=[(start(1,2),b"")]
        for h in range(1,4):
            block=msg(20,num(5,h)+msg(6,num(1,100+h))+msg(7,b"next")+msg(8,b"proposer"))
            items.extend([(block,batch(b"staking",[record(h,h*10**6)])),(msg(11),b"")])
        replies=run(items+[query(1),query(1,2),query(2),query(3)])
        self.assertEqual([k for k,v in replies[-4:]],[7,7,7,7])
        self.assertEqual(dict(fields(replies[-4][1])), {
            1:22, 3:b"rpc error: code = NotFound desc = historical info for height 1 not found: key not found",
            9:3, 10:b"sdk",
        })
        for h,(_,body) in enumerate(replies[-3:],1):
            hist=dict(fields(dict(fields(body))[7]))[1]
            header=dict(fields(dict(fields(hist))[1]))
            self.assertEqual((header[3],header[9],header[14]),(h,b"next",b"proposer"))
            if h>1:
                self.assertEqual(header[11],dict(fields(replies[2*h-3][1]))[5])
                self.assertEqual(dict(fields(hist))[2],record(h-1,(h-1)*10**6)[1])
            else:
                self.assertNotIn(2,dict(fields(hist)))

    def test_slash_before_history(self):
        first=record(1,50000000)
        old=(first[0],first[1]+num(4,3))
        jailed=record(1,49000000,True)
        changed=(jailed[0],jailed[1]+num(4,2)+num(8,2))
        path=b"/cosmos.staking.v1beta1.Query/HistoricalInfo"
        probe=msg(6,msg(1,num(1,2))+msg(2,path))
        replies=run([(start(1,3),b""),(msg(20,num(5,1)),batch(b"staking",[old])),
                     (msg(11),b""),(msg(20,num(5,2)),batch(b"staking",[changed])),
                     (msg(11),b""),(probe,b"")])
        info=dict(fields(dict(fields(replies[-1][1]))[7]))[1]
        validator=dict(fields(dict(fields(info))[2]))
        self.assertEqual((validator[3],validator[4],validator[5]),(1,3,b"49000000"))
        self.assertNotIn(8,validator)

    def test_index_lifecycle(self):
        def query(key):
            return msg(6,msg(1,key)+msg(2,b"/store/staking/key")),b""
        def rank(power):
            return query(b"\x23"+power.to_bytes(8,"big")+b"\x14"+bytes([254])*20)
        consensus=query(b"\x22\x14"+hashlib.sha256(key(1)).digest()[:20])
        addr=bytes([1])*20
        items=[(start(1),b"")]
        for h,entry in enumerate((record(1,1500000),record(1,2100000),record(1,2100000,True)),1):
            items.extend([(msg(20,num(5,h)),batch(b"staking",[entry])),(msg(11),b""),consensus,rank(1),rank(2)])
        deletion=frame(b"staking")+frame(frame(entry[0])+b"\x00")
        items.extend([(msg(20,num(5,4)),deletion),(msg(11),b""),consensus])
        self.assertEqual([dict(fields(v)).get(7) for k,v in run(items) if k==7],
                         [addr,addr,None,addr,None,addr,addr,None,None,None])

    def test_delegation_rounding(self):
        from test_bank import A
        operator=b"celestiavaloper1sn4ar00k4tn9rh82nnxxqjra4t5rap7dykkzd9"
        addr=bytes.fromhex("84ebd1bdf6aae651dcea9ccc60487daae83e87cd")
        lp=bytes([len(addr)])+addr
        route=b"/cosmos.staking.v1beta1.Query/Delegation"
        q=msg(6,msg(1,msg(1,A)+msg(2,operator))+msg(2,route))
        scale=10**18
        for tokens,shares,total in [(1,2*scale-1,2*scale),(1,2*scale-2,2*scale),
                                    (10**21,10**36-19,10**36),(10**22,10**37,3*10**37)]:
            val=msg(1,operator)+msg(2,msg(1,b"/cosmos.crypto.ed25519.PubKey")+msg(2,msg(1,key(1))))
            val+=msg(5,str(tokens).encode())+msg(6,str(total).encode())
            delegation=msg(1,A)+msg(2,operator)+msg(3,str(shares).encode())
            writes=batch(b"staking",[(b"\x21"+lp,val),(b"\x31"+lp+lp,delegation)])
            result=run([(start(1),b""),(msg(20,num(5,1)),writes),(msg(11),b""),(q,b"")])
            value=dict(fields(result[-1][1]))[7]
            inner=dict(fields(value))[1]
            balance=dict(fields(inner))[2]
            expected=(tokens*shares*scale+total//2)//total//scale
            self.assertEqual(int(dict(fields(balance))[2]),expected)

    def test_stored_updates(self):
        def query(k):
            return msg(6,msg(1,k)+msg(2,b"/store/staking/key")),b""
        block=msg(20,num(5,1)),batch(b"staking",[record(1,1500000),record(2,9999999)])
        replies=run([(start(2),b""),block,(msg(11),b""),query(b"\x12"),query(b"\x61")])
        self.assertEqual(dict(fields(replies[3][1]))[7],msg(1,b"10"))
        self.assertEqual(dict(fields(replies[4][1]))[7],msg(1,update(2,9))+msg(1,update(1,1)))


if __name__=="__main__":
    from pathlib import Path
    import os
    from test_params import compare
    for devnet in ["empty","staking","staking-lifecycle"]:
        path=Path(os.getenv("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/devnet"/devnet/"genesis.json"
        app=json.loads(path.read_text())["app_state"]
        validator=app["genutil"]["gen_txs"][0]["body"]["messages"][0]["validator_address"].encode()
        account=app["auth"]["accounts"][0]["address"].encode()
        pair=msg(1,account)+msg(2,validator)
        routes=[(b"Params",b""),(b"Pool",b""),(b"Validator",msg(1,validator)),
                (b"Delegation",pair),(b"DelegatorValidator",pair),(b"HistoricalInfo",num(1,1))]
        compare([(b"/cosmos.staking.v1beta1.Query/"+k,v) for k,v in routes],devnet)
        print(f"{devnet}: matched 24 historical staking responses")
