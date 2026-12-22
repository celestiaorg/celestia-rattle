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


def transaction(keys, accounts, senders, payer, sequences, gas=300000, aux=(), *,
                messages=None, chain=b"bank-test", first_account=12, fee_amount=1200, genesis_mode=False):
    if messages is None:
        messages = [send(accounts[i], accounts[(i+1)%len(keys)], 9+i) for i in senders]
    body = b"".join(msg(1, item) for item in messages)
    order = list(dict.fromkeys(senders + ([] if payer is None else [payer])))
    auth = b""
    public_keys = {}
    for i in order:
        url = b"/cosmos.crypto." + keys[i].curve.name.encode() + b".PubKey"
        pk = msg(1,url)+msg(2,msg(1,public(keys[i])))
        public_keys[i] = pk
        signer = msg(1,pk)+msg(2,msg(1,num(1,3 if i in aux else 1)))+num(3,sequences[i])
        auth += msg(1,signer)
    fee = msg(1,msg(1,b"utia")+msg(2,str(fee_amount).encode()))+num(2,gas)
    if payer is not None:
        fee += msg(3,accounts[payer])
    raw = msg(1,body)+msg(2,auth+msg(2,fee))
    tx = raw
    for i in order:
        number = b"" if genesis_mode else num(4,first_account+i)
        doc = raw+msg(3,chain)+number
        if i in aux:
            doc = (msg(1,body)+msg(2,public_keys[i])+msg(3,chain)
                   +number+num(5,sequences[i]))
        r,s = utils.decode_dss_signature(keys[i].sign(doc,ec.ECDSA(hashes.SHA256())))
        s = min(s, keys[i].curve.group_order-s)
        tx += msg(3,r.to_bytes(32,"big")+s.to_bytes(32,"big"))
    return tx


def check(curves):
    keys = [ec.generate_private_key(curve()) for curve in curves]
    accounts = [address(k) for k in keys]
    initial = genesis(accounts)
    reqs = [initial]
    seq = [7,8,9]
    batches = [([0,1],None,()), ([1,0,1],0,()), ([1],2,()), ([2,1,0],None,()),
               ([0,1],None,(1,)), ([1],0,(1,)), ([2,1,0],1,(2,0))]
    for height,(senders,payer,aux) in enumerate(batches,1):
        tx = transaction(keys,accounts,senders,payer,seq,aux=aux)
        if height == 1:
            bad = tx[:-1]+bytes([tx[-1]^1])
            unsigned_fee = transaction(keys,accounts,senders,payer,seq,aux=(0,1))
            sigs = [sig for tag,sig in fields(tx) if tag==3]
            prefix = tx[:-sum(len(msg(3,sig)) for sig in sigs)]
            reordered = prefix + b"".join(msg(3,sig) for sig in reversed(sigs))
            changed_fee = tx.replace(msg(2,b"1200"),msg(2,b"1300"),1)
            reqs_bad = [initial,block(1,bad,unsigned_fee,reordered,changed_fee,tx),msg(11)]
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
    assert len(events) == len(commits) == len(batches)
    for i,(got,expected) in enumerate(zip(results,events,strict=True)):
        assert commits[i] == roots[i*32:i*32+32], (i,dict(fields(got)).get(3))
        assert got == expected, (i,dict(fields(got)).get(6),dict(fields(expected)).get(6))
    replies = execute(reqs_bad)
    body = replies[1][1]
    *invalid,good = [v for k,v in fields(body) if k==2]
    assert len(invalid)==4 and all(dict(fields(r)).get(1,0)!=0 for r in invalid)
    assert good==events[0] and dict(fields(body))[5]==commits[0]
    print([k.curve.name for k in keys], "matched seven direct and DirectAux blocks and rejected four mutations")


if __name__ == "__main__":
    check([ec.SECP256K1]*3)
    check([ec.SECP256R1,ec.SECP256K1,ec.SECP256R1])
