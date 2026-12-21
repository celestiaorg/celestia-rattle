"""Run a pre-funded validator set without externally supplied writes."""
import base64
import json
import subprocess
import unittest
from protocol import fields, msg, num, frame, HERE
from test_auth import initial, payment
from test_bank import run, A, B, block

POOL="celestia1fl48vsnmsdzcv85q5d2q4z5ajdha8yu3y3clr6"
OPERATOR="celestiavaloper1sn4ar00k4tn9rh82nnxxqjra4t5rap7dykkzd9"
EPOCH="1970-01-01T00:00:00Z"


def bonded(pool=5000000):
    data=dict(fields(dict(fields(initial()))[5]))
    app=json.loads(data[5])
    app["bank"]["balances"].append({"address":POOL,"coins":[{"denom":"utia","amount":str(pool)}]})
    app["bank"]["supply"][0]["amount"]=str(10**12+pool)
    app["genutil"]={"gen_txs":[]}
    pk={"@type":"/cosmos.crypto.ed25519.PubKey","key":base64.b64encode(bytes(range(32))).decode()}
    val={"operator_address":OPERATOR,"consensus_pubkey":pk,"status":"BOND_STATUS_BONDED",
         "tokens":"5000000","delegator_shares":"5000000.000000000000000000",
         "description":{"moniker":"val"},"unbonding_time":EPOCH,"unbonding_height":"0",
         "commission":{"commission_rates":{"rate":"0.1","max_rate":"0.2","max_change_rate":"0.01"},
                       "update_time":EPOCH},"min_self_delegation":"1"}
    delegation={"delegator_address":A.decode(),"validator_address":OPERATOR,"shares":"5000000"}
    app["staking"]={"params":{"max_validators":100,"max_entries":7,"historical_entries":4,
                    "bond_denom":"utia","unbonding_time":"1213200s","min_commission_rate":"0.05"},
                    "last_total_power":"0","validators":[val],"delegations":[delegation]}
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


class Bonded(unittest.TestCase):
    def test_funded(self):
        path=b"/cosmos.staking.v1beta1.Query/Pool"
        replies=run([bonded(4999999),bonded(),block(1),msg(11),msg(6,msg(2,path))])
        self.assertEqual([k for k,_ in replies],[1,6,21,12,7])
        self.assertEqual(dict(fields(dict(fields(replies[1][1]))[2]))[2],5)
        pool=dict(fields(dict(fields(replies[-1][1]))[7]))[1]
        self.assertEqual(dict(fields(pool)),{1:b"0",2:b"5000000"})


if __name__=="__main__":
    items=[bonded()]
    for h in range(1,51):
        items.extend([block(h,payment(A,B,h,6+h,3)),msg(11)])
    rust=subprocess.check_output([HERE.parent/"target/bank_oracle"],input=b"".join(map(frame,items)))
    actual=[dict(fields(v))[5] for k,v in run(items) if k==21]
    assert len(rust)==32*50 and len(actual)==50
    for i,root in enumerate(actual):
        assert root==rust[i*32:i*32+32],(i+1,root.hex(),rust[i*32:i*32+32].hex())
    print("Matched 50 standalone auth, bank, mint and staking commitments")
