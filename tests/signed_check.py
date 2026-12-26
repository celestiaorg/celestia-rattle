"""Ephemeral direct signing. Requires cryptography >= 45, signed and oracle builds."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives import hashes, serialization
from protocol import HERE, fields, frame, frames, msg, num
from test_auth import initial
from test_bank import run, block, B, query, send, balance, genesis
from test import cli

TARGET=HERE.parent/"target"


def execute(requests,*args,latest_proofs=False):
    data=b"".join(map(frame,requests))
    raw=subprocess.check_output([TARGET/"celestia-signed","abci-signed-latest" if latest_proofs else "abci-signed",*args],input=data)
    results=[next(fields(x)) for x in frames(raw)]
    assert len(results)==len(requests)
    return results


def public(key):
    return key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.CompressedPoint)


def address(key):
    if isinstance(key.curve, ec.SECP256R1):
        prefix = hashlib.sha256(b"cosmos.crypto.secp256r1.PubKey").digest()
        raw = hashlib.sha256(prefix + public(key)).digest()
    else:
        raw=hashlib.new("ripemd160",hashlib.sha256(public(key)).digest()).digest()
    return bech32(raw)


def bech32(raw):
    path=b"/cosmos.auth.v1beta1.Query/AddressBytesToString"
    response=run([initial(),block(1),msg(11),msg(6,msg(1,msg(1,raw))+msg(2,path))])[-1][1]
    return dict(fields(dict(fields(response))[7]))[1]


def start(sender):
    data=dict(fields(dict(fields(initial()))[5]))
    app=json.loads(data[5])
    app["blob"]={"params":{"gov_max_square_size":"128","gas_per_blob_byte":8}}
    app["minfee"]={"params":{"network_min_gas_price":"0.000001"}}
    app["auth"]["accounts"][0].update(address=sender.decode(),account_number="12")
    app["bank"]["balances"][0]["address"]=sender.decode()
    return msg(5,msg(1,data[1])+msg(2,data[2])+msg(5,json.dumps(app).encode())+num(6,1))


def sign(key,sender,seq=7,chain=b"bank-test",account=12,mode=1,timeout=0,messages=None,gas=200000,memo=b"",fee_amount=800,fee_coins=None,granter=b""):
    body=b"".join(msg(1,m) for m in (messages or [send(sender,B,37)]))+(msg(2,memo) if memo else b"")+num(3,timeout)
    pk=msg(1,b"/cosmos.crypto.secp256k1.PubKey")+msg(2,msg(1,public(key)))
    signer=msg(1,pk)+msg(2,msg(1,num(1,mode)))+num(3,seq)
    if fee_coins is None:fee_coins=[(b"utia",fee_amount)]
    fee=b"".join(msg(1,msg(1,d)+msg(2,str(n).encode())) for d,n in fee_coins)+num(2,gas)
    if granter:fee+=msg(4,granter)
    auth=msg(1,signer)+msg(2,fee)
    doc=msg(1,body)+msg(2,auth)+msg(3,chain)+(num(4,account) if account else b"")
    der=key.sign(doc,ec.ECDSA(hashes.SHA256(),deterministic_signing=True))
    r,s=utils.decode_dss_signature(der)
    s=min(s,key.curve.group_order-s)
    signature=r.to_bytes(32,"big")+s.to_bytes(32,"big")
    return msg(1,body)+msg(2,auth)+msg(3,signature)


if __name__=="__main__":
    key=ec.generate_private_key(ec.SECP256K1())
    sender=address(key)
    good=sign(key,sender)
    bad=[sign(key,sender,chain=b"other-chain"),sign(key,sender,account=11),
         good[:-1]+bytes([good[-1]^1]),good.replace(msg(2,b"37"),msg(2,b"38"),1)]
    encoded=b"".join(frame(msg(1,item)) for item in [good]+bad)
    expected=subprocess.check_output([TARGET/"sign_oracle"],input=encoded)
    assert expected.split()==[b"true"]+[b"false"]*4
    bad.extend([sign(ec.generate_private_key(ec.SECP256K1()),sender),sign(key,sender,mode=2),
                good+msg(3,b"x"*64)])
    checks=[msg(8,msg(1,t)) for t in bad+[good,good]]
    proposal=msg(16,num(1,100000)+b"".join(msg(2,t) for t in bad+[good])+num(5,1))
    def process(tx):
        ods=cli("construct",128,64,data=frame(tx))
        return msg(17,msg(1,tx)+num(5,1)+num(9,1)+msg(10,cli("hash",data=ods)))
    requests=[genesis(),start(sender),proposal,process(good),process(bad[0])]+checks+[block(1,*bad,good),msg(11),query(B),query(sender)]
    with tempfile.TemporaryDirectory() as folder:
        path=Path(folder)/"signed"
        replies=execute(requests,path)
        assert [k for k,v in replies[:3]]==[1,6,17],replies[:3]
        assert [v for k,v in fields(replies[2][1]) if k==1]==[good]
        assert [dict(fields(v))[1] for k,v in replies if k==18]==[1,2]
        codes=[dict(fields(v)).get(1,0) for k,v in replies if k==9]
        assert len(codes)==len(checks) and all(codes[:-2]) and codes[-2:]==[0,32],codes
        results=[dict(fields(v)).get(1,0) for k,v in fields(replies[-4][1]) if k==2]
        assert len(results)==len(bad)+1 and all(results[:-1]) and results[-1]==0,results
        assert [balance(v) for k,v in replies if k==7]==[37,10**12-837]
        timeout=sign(key,sender,seq=8,timeout=1)
        second=sign(key,sender,seq=8)
        again=execute([block(2,good,timeout,second),msg(11),query(B)],path)
        assert [dict(fields(v)).get(1,0) for k,v in fields(again[0][1]) if k==2]==[32,30,0]
        assert balance(again[-1][1])==74
        cli("abci-sim",path,data=frame(msg(3)),invalid=True)
    items=[start(sender)]
    for h in range(1,26):
        t=sign(key,sender,6+h)
        items.extend([block(h,t),msg(11)])
    rust=subprocess.check_output([TARGET/"bank_oracle","--signed"],input=b"".join(map(frame,items)))
    replies=execute(items)
    roots=[dict(fields(v))[5] for k,v in replies if k==21]
    events=subprocess.check_output([TARGET/"bank_oracle","--signed","--events","--gas"],input=b"".join(map(frame,items)))
    actual=[result for k,v in replies if k==21 for i,result in fields(v) if i==2]
    assert len(actual)==25 and list(frames(events))==actual
    assert len(roots)==25 and len(rust)==800
    for i,root in enumerate(roots):
        assert root==rust[i*32:i*32+32],(i+1,root.hex(),rust[i*32:i*32+32].hex())
    print("Matched 25 commitments using live x_ante and the Rust router")
    print("Matched Rust direct signatures and checked authorization, fees, sequence, timeout and journal replay")
