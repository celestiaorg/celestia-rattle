"""Gas limits and encoded KV lengths on the direct signature path."""
from cryptography.hazmat.primitives.asymmetric import ec
import subprocess
from signed_check import address, execute, sign, start, TARGET
from test_bank import B, send, block, balance, query
from test_payment import sample
from protocol import msg, fields, frame, frames


def result(tx,sender):
    items=[start(sender),block(1,tx),msg(11),query(sender),query(B)]
    replies=execute(items)
    value=dict(fields(replies[1][1]))
    accounts=[balance(v) for k,v in replies if k==7]
    return value[2],value[5],accounts


def reference(tx,sender):
    data=b"".join(map(frame,[start(sender),block(1,tx),msg(11)]))
    cmd=[TARGET/"bank_oracle","--signed","--gas"]
    root=subprocess.check_output(cmd,input=data)
    raw=subprocess.check_output(cmd+["--events"],input=data)
    return next(frames(raw)), root


def blobs(sender,n):
    sdk=dict(fields(sample(n)))[1]
    any_msg=dict(fields(dict(fields(sdk))[1]))[1]
    from test_bank import A
    return any_msg.replace(A,sender)


if __name__=="__main__":
    key=ec.generate_private_key(ec.SECP256K1())
    sender=address(key)
    cases=[([send(sender,B,1)],b""),([send(sender,B,10**12-800)],b""),
           ([send(sender,B,5),send(sender,B,7)],"é".encode()*128),
           ([send(sender,sender,77)],b"memo")]
    from test_multisend import multi
    cases.append(([multi(sender)],b""))
    cases.extend(([blobs(sender,n)],b"") for n in (1,478,479,960,3000))
    for messages,memo in cases:
        def make(limit):
            return sign(key,sender,messages=messages,memo=memo,gas=limit)
        tx=make(200000)
        want,root=reference(tx,sender)
        actual,got,_=result(tx,sender)
        assert root==got
        limit=dict(fields(want))[6]
        assert actual==want,(limit,dict(fields(actual)).get(6))
        good=make(limit)
        expected,root=reference(good,sender)
        actual,got,_=result(good,sender)
        assert actual==expected and got==root and dict(fields(actual))[6]==limit
        bad=make(limit-1)
        _,root=reference(bad,sender)
        actual,got,balances=result(bad,sender)
        assert got==root and dict(fields(actual))[1]==11 and balances==[10**12-800,0]
    for tx,code in [(sign(key,sender,gas=10000),11),(sign(key,sender,memo=b"x"*257),12)]:
        actual,_,balances=result(tx,sender)
        assert dict(fields(actual))[1]==code and balances==[10**12,0]
    print("Matched 30 signed bank and blob commitments at, above and below gas limits")
