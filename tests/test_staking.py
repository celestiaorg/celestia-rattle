"""Validator election, stable ordering, power rounding and rollback."""
import json
import unittest
from protocol import fields, frame, frames, msg, num
from test import cli
from test_proof import batch


def start(maximum):
    app={"staking":{"params":{"max_validators":maximum},"validators":[]},"genutil":{"gen_txs":[]}}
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

    def test_stored_updates(self):
        def query(k):
            return msg(6,msg(1,k)+msg(2,b"/store/staking/key")),b""
        block=msg(20,num(5,1)),batch(b"staking",[record(1,1500000),record(2,9999999)])
        replies=run([(start(2),b""),block,(msg(11),b""),query(b"\x12"),query(b"\x61")])
        self.assertEqual(dict(fields(replies[3][1]))[7],msg(1,b"10"))
        self.assertEqual(dict(fields(replies[4][1]))[7],msg(1,update(2,9))+msg(1,update(1,1)))
