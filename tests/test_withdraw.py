"""Distribution payouts, withdrawal address changes and rollback."""
import json
from protocol import msg,fields,num
from test_bank import A,B,block,run,send,balance,query
from test_bonded import OPERATOR
from test_delegate import batch
from test_rewards import scenario,compare

PREFIX=b"/cosmos.distribution.v1beta1.Msg"


def message(name,addr,dest=None):
    body=msg(1,addr)+(msg(2,dest) if dest else b"")
    return msg(1,PREFIX+name)+msg(2,body)


def payments():
    items=scenario()
    operator=OPERATOR.encode()
    commission=message(b"WithdrawValidatorCommission",operator)
    reward=message(b"WithdrawDelegatorReward",A,operator)
    change=message(b"SetWithdrawAddress",A,B)
    for h,tx in enumerate([batch(11,commission),batch(12,reward),
                           batch(13,change,commission,reward,send(A,B,10**15)),
                           batch(14,change,commission,reward),
                           batch(15,reward,reward)],13):
        body=dict(fields(block(h,tx)))[20]+msg(2,dict(fields(dict(fields(items[23]))[20]))[2])
        items.extend([msg(20,body),msg(11)])
    return items


def vesting(kind,end):
    items=payments()[:29]
    data=dict(fields(dict(fields(items[0]))[5]))
    app=json.loads(data[5])
    base=app["auth"]["accounts"][0]
    base.pop("@type")
    vest={"base_account":base,"original_vesting":[{"denom":"utia","amount":"500000000"}],
          "end_time":str(end),"delegated_free":[],"delegated_vesting":[]}
    entry={"@type":"/cosmos.vesting.v1beta1."+kind,"base_vesting_account":vest}
    if kind=="ContinuousVestingAccount":
        entry["start_time"]="100"
    app["auth"]["accounts"]=[entry]
    items[0]=msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))
    return items


if __name__=="__main__":
    for kind in ("ContinuousVestingAccount","DelayedVestingAccount"):
        for end in (150,300):
            compare(vesting(kind,end))
    print("Matched 56 commitments with active and expired vesting schedules")
    items=payments()
    compare(items)
    result=run(items+[query(B,h) for h in (14,15,16,17)])
    first,failed,changed,final=[balance(v) for k,v in result if k==7]
    assert first==failed and changed>failed and final>changed
    print("Matched 17 commitments and router results including reward and commission withdrawals")
