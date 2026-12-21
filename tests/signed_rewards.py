"""Direct signed validator commission, delegation reward and payout redirection."""
import json
import subprocess
from cryptography.hazmat.primitives.asymmetric import ec
from protocol import fields, frame, frames, msg, num
from signed_check import TARGET, address, execute, sign, start
from test_bank import B, block, query, balance
from test_downtime import ADDR
from test_rewards import initial
from test_withdraw import message


def operator(sender):
    # Same account bytes, with the validator operator prefix and checksum.
    alphabet=b"qpzry9x8gf2tvdw0s3jn54khce6mua7l"
    hrp=b"celestiavaloper"
    symbols=sender.split(b"1",1)[1][:-6]
    state=1
    values=[b>>5 for b in hrp]+[0]+[b&31 for b in hrp]
    for value in values+[alphabet.index(b) for b in symbols]+[0]*6:
        high=state>>25
        state=((state & 0x1ffffff)<<5)^value
        for i,g in enumerate([0x3b6a57b2,0x26508e6d,0x1ea119fa,0x3d4233dd,0x2a1462b3]):
            if high>>i & 1:
                state ^= g
    return hrp+b"1"+symbols+bytes(alphabet[((state^1)>>(i*5))&31] for i in reversed(range(6)))


def genesis(sender,op):
    data=dict(fields(dict(fields(initial()))[5]))
    app=json.loads(data[5])
    signed=json.loads(dict(fields(dict(fields(start(sender)))[5]))[5])
    for module in ("auth","minfee","blob"):
        app[module]=signed[module]
    app["bank"]["balances"][0]["address"]=sender.decode()
    app["staking"]["validators"][0]["operator_address"]=op.decode()
    app["staking"]["delegations"][0].update(delegator_address=sender.decode(),
                                             validator_address=op.decode())
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


if __name__=="__main__":
    key=ec.generate_private_key(ec.SECP256K1())
    sender=address(key)
    op=operator(sender)
    items=[genesis(sender,op),block(1),msg(11)]
    commission=message(b"WithdrawValidatorCommission",op)
    reward=message(b"WithdrawDelegatorReward",sender,op)
    redirect=message(b"SetWithdrawAddress",sender,B)
    for h,batch in enumerate([[commission],[reward],[redirect,reward,commission]],2):
        tx=sign(key,sender,seq=5+h,messages=batch)
        vote=msg(1,msg(1,ADDR)+num(3,5))+num(3,2)
        body=dict(fields(block(h,tx)))[20]+msg(2,msg(2,vote))
        items.extend([msg(20,body),msg(11)])
    raw=b"".join(map(frame,items))
    cmd=[TARGET/"bank_oracle","--signed","--gas"]
    rust=subprocess.check_output(cmd,input=raw)
    expected=subprocess.check_output(cmd+["--events"],input=raw)
    replies=execute(items+[query(B)])
    roots=[dict(fields(v))[5] for k,v in replies if k==21]
    results=[r for k,v in replies if k==21 for tag,r in fields(v) if tag==2]
    assert len(results)==3
    # The commission-only transaction is fully metered.
    assert next(frames(expected)) == results[0]
    assert [[(tag,v) for tag,v in fields(raw) if tag!=6] for raw in frames(expected)]==[
        [(tag,v) for tag,v in fields(raw) if tag!=6] for raw in results]
    assert len(roots)==4 and b"".join(roots)==rust
    assert balance(replies[-1][1])>0
    print("Matched four signed distribution commitments and three router results including commission gas")
