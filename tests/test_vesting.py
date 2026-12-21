"""Exercise fee and message locks using live SDK keeper branches."""
import json
import subprocess
import unittest
from protocol import fields, msg, num, frame, HERE
from test_auth import initial, payment
from test_bank import run, A, B, block, query, balance

TYPES=["ContinuousVestingAccount","DelayedVestingAccount","PeriodicVestingAccount","PermanentLockedAccount"]


def coins(n):
    return [{"denom":"utia","amount":str(n)}]


def genesis(kind,delegated=0):
    data=dict(fields(dict(fields(initial()))[5]))
    app=json.loads(data[5])
    app["bank"]["balances"][0]["coins"]=coins(1001)
    app["bank"]["supply"]=coins(1001)
    base=app["auth"]["accounts"][0]
    base.pop("@type")
    vesting={"base_account":base,"original_vesting":coins(1001),"end_time":"130",
             "delegated_free":[],"delegated_vesting":coins(delegated) if delegated else []}
    account={"@type":"/cosmos.vesting.v1beta1."+kind,"base_vesting_account":vesting}
    if kind==TYPES[3]:
        vesting["end_time"]="0"
    if kind in (TYPES[0],TYPES[2]):
        account["start_time"]="100"
    if kind==TYPES[2]:
        account["vesting_periods"]=[{"length":"10","amount":coins(400)},{"length":"20","amount":coins(601)}]
    app["auth"]["accounts"]=[account]
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


def scenario(kind,delegated):
    items=[genesis(kind,delegated)]
    for h in range(1,9):
        # The first message tests fee rollback. Zero-fee attempts below
        # advance sequences even when the transfer itself is locked.
        seq=7+2*(h-1)
        items.extend([block(h,payment(A,B,100,seq,2000),payment(A,B,150,seq),
                            payment(A,B,1,seq+1)),msg(11)])
    return items


class Vesting(unittest.TestCase):
    def test_unlock(self):
        for kind,expected in zip(TYPES,([167,334,500,667,834,1001],[0]*5+[1001],
                                       [0,400,400,400,400,1001],[0]*6)):
            for h,n in enumerate(expected,1):
                attempts=[payment(A,B,n+1,7)]
                if n:
                    attempts.append(payment(A,B,n,8))
                items=[genesis(kind)]+[r for i in range(1,h) for r in (block(i),msg(11))]
                replies=run(items+[block(h,*attempts),msg(11),query(B)])
                self.assertEqual(balance(replies[-1][1]),n,(kind,h))

    def test_locked_fee(self):
        items=[genesis(TYPES[3],5),block(1,payment(A,B,1,7,6),payment(A,B,3,7,2)),msg(11),query(B)]
        replies=run(items)
        self.assertEqual(balance(replies[-1][1]),3)


if __name__=="__main__":
    for kind in TYPES:
        for delegated in (0,37):
            items=scenario(kind,delegated)
            rust=subprocess.check_output([HERE.parent/"target/bank_oracle"],input=b"".join(map(frame,items)))
            actual=[dict(fields(v))[5] for k,v in run(items) if k==21]
            assert len(rust)==32*8 and len(actual)==8
            for i,root in enumerate(actual):
                assert root==rust[i*32:i*32+32],(kind,delegated,i+1,root.hex(),rust[i*32:i*32+32].hex())
    print("Matched 64 SDK keeper commitments with vesting")
