"""Compare direct multi-account authorization with x/ante and the SDK bank router."""
import json
import subprocess
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from protocol import fields, frame, frames, msg, num
from signed_check import TARGET, address, execute, public, start
from test_bank import block, send


def genesis(accounts):
    req = dict(fields(dict(fields(start(accounts[0])))[5]))
    app = json.loads(req[5])
    for i, addr in enumerate(accounts[1:], 1):
        app["auth"]["accounts"].append(dict(app["auth"]["accounts"][0], address=addr.decode(),
                                               account_number=str(12+i), sequence=str(7+i)))
        app["bank"]["balances"].append(dict(app["bank"]["balances"][0], address=addr.decode()))
    app["bank"]["supply"][0]["amount"] = str(10**12*len(accounts))
    return msg(5, msg(1,req[1])+msg(2,req[2])+msg(5,json.dumps(app).encode())+num(6,1))


def transaction(keys, accounts, senders, payer, sequences, gas=300000):
    body = b"".join(msg(1,send(accounts[i],accounts[(i+1)%len(keys)],9+i)) for i in senders)
    order = list(dict.fromkeys(senders + ([] if payer is None else [payer])))
    auth = b""
    for i in order:
        pk = msg(1,b"/cosmos.crypto.secp256k1.PubKey")+msg(2,msg(1,public(keys[i])))
        signer = msg(1,pk)+msg(2,msg(1,num(1,1)))+num(3,sequences[i])
        auth += msg(1,signer)
    fee = msg(1,msg(1,b"utia")+msg(2,b"1200"))+num(2,gas)
    if payer is not None:
        fee += msg(3,accounts[payer])
    raw = msg(1,body)+msg(2,auth+msg(2,fee))
    tx = raw
    for i in order:
        doc = raw+msg(3,b"bank-test")+num(4,12+i)
        r,s = utils.decode_dss_signature(keys[i].sign(doc,ec.ECDSA(hashes.SHA256())))
        s = min(s, keys[i].curve.group_order-s)
        tx += msg(3,r.to_bytes(32,"big")+s.to_bytes(32,"big"))
    return tx


def check():
    keys = [ec.generate_private_key(ec.SECP256K1()) for _ in range(3)]
    accounts = [address(k) for k in keys]
    initial = genesis(accounts)
    reqs = [initial]
    seq = [7,8,9]
    for height,(senders,payer) in enumerate([([0,1],None), ([1,0,1],0), ([1],2), ([2,1,0],None)],1):
        tx = transaction(keys,accounts,senders,payer,seq)
        if height == 1:
            bad = tx[:-1]+bytes([tx[-1]^1])
            reqs_bad = [initial,block(1,bad,tx),msg(11)]
        reqs.extend([block(height,tx),msg(11)])
        for i in set(senders + ([] if payer is None else [payer])):
            seq[i] += 1
    cmd = [TARGET/"bank_oracle","--signed","--gas"]
    raw = b"".join(map(frame,reqs))
    roots = subprocess.check_output(cmd,input=raw)
    events = list(frames(subprocess.check_output(cmd+["--events","--full-result"],input=raw)))
    replies = execute(reqs)
    commits = [dict(fields(v))[5] for k,v in replies if k==21]
    results = [r for k,v in replies if k==21 for tag,r in fields(v) if tag==2]
    assert len(events) == len(commits) == 4
    for i,(got,expected) in enumerate(zip(results,events,strict=True)):
        assert commits[i] == roots[i*32:i*32+32], (i,dict(fields(got)).get(3))
        assert got == expected, (i,dict(fields(got)).get(6),dict(fields(expected)).get(6))
    replies = execute(reqs_bad)
    body = replies[1][1]
    bad,good = [v for k,v in fields(body) if k==2]
    assert dict(fields(bad))[1]==4 and good==events[0] and dict(fields(body))[5]==commits[0]
    print("Matched four multi-account blocks and rejected a modified second signature")


if __name__ == "__main__":
    check()
