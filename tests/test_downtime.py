"""Standalone downtime burn with outstanding unbonding delegations."""
import json
import subprocess
import unittest

from protocol import fields, frame, HERE, msg, num
from test_bank import A, balance, block, query, run
from test_bonded import EPOCH, POOL
from test_delegate import batch
from test_slashing import CONS
from test_unbond import WAITING, genesis, withdraw

ADDR = bytes.fromhex("8bfb8a575fe59e4bc6295e798680223129ea09ea")


def start():
    data = dict(fields(dict(fields(genesis()))[5]))
    app = json.loads(data[5])
    validator = app["staking"]["validators"][0]
    validator["consensus_pubkey"]["key"] = "ZxeOlthyMAJk0kyLuAxZ9jQn7+1M8PXf9D1DXBMqVPE="
    info = {"address":CONS.decode(), "jailed_until":EPOCH}
    app["slashing"] = {
        "params":{"signed_blocks_window":"4","min_signed_per_window":"1.0",
                  "downtime_jail_duration":"60s","slash_fraction_double_sign":"0.02",
                  "slash_fraction_downtime":"0.1"},
        "signing_infos":[{"address":CONS.decode(),"validator_signing_info":info}],
        "missed_blocks":[],
    }
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


def scenario(undelegate=True):
    items = [start()]
    for h in range(1,10):
        txs = [batch(7,withdraw(A,100000),withdraw(A,150000))] if h==4 and undelegate else []
        body = dict(fields(block(h,*txs)))[20]
        if 1<h<=6:
            vote = msg(1,msg(1,ADDR)+num(3,5))+num(3,1 if h==3 else 2)
            body += msg(2,msg(2,vote))
        items.extend([msg(20,body),msg(11)])
    return items


class Downtime(unittest.TestCase):
    def test_slash(self):
        items = scenario()
        replies = run(items+[query(POOL.encode(),5),query(WAITING,5),query(WAITING,7),query(A,7)])
        self.assertEqual([k for k,_ in replies[:19]],[6]+[21,12]*9)
        self.assertEqual([balance(v) for k,v in replies if k==7],
                         [0,4500000,4275000,10**12-3+225000])


if __name__=="__main__":
    items = scenario()
    rust = subprocess.check_output([HERE.parent/"target/bank_oracle"],
                                   input=b"".join(map(frame,items)))
    actual = [dict(fields(v))[5] for k,v in run(items) if k==21]
    assert len(rust)==32*9 and len(actual)==9
    for i,root in enumerate(actual):
        assert root==rust[i*32:i*32+32],(i+1,root.hex(),rust[i*32:i*32+32].hex())
    print("Matched nine standalone commitments with slashing and unbonding")
