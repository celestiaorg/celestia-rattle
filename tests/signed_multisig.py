"""Verify nested threshold accounts against live celestia-rs ante and routing."""
import hashlib
import subprocess
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from protocol import fields, frame, frames, msg, num
from signed_check import TARGET, bech32, execute, public, start
from test_bank import B, block, send


def key_bytes(node):
    if isinstance(node, tuple):
        threshold, children = node
        keys = [key_bytes(child) for child in children]
        data = num(1,threshold)+b"".join(msg(2,k) for k,_ in keys)
        amino = bytes.fromhex("22c1f7e2")+num(1,threshold)+b"".join(msg(2,k) for _,k in keys)
        return msg(1,b"/cosmos.crypto.multisig.LegacyAminoPubKey")+msg(2,data),amino
    pk = public(node)
    return (msg(1,b"/cosmos.crypto.secp256k1.PubKey")+msg(2,msg(1,pk)),
            bytes.fromhex("eb5ae987")+frame(pk))


def mode(node, selected):
    if not isinstance(node,tuple):
        return msg(1,num(1,selected))
    _,children = node
    bits = sum(128>>i for i in selected)
    bitmap = num(1,len(children))+msg(2,bytes([bits]))
    return msg(2,msg(1,bitmap)+b"".join(msg(2,mode(children[i],selected[i])) for i in sorted(selected)))


def signature(node, selected, docs):
    if isinstance(node,tuple):
        return b"".join(msg(1,signature(node[1][i],selected[i],docs)) for i in sorted(selected))
    r,s = utils.decode_dss_signature(node.sign(docs[selected],ec.ECDSA(hashes.SHA256())))
    return r.to_bytes(32,"big")+min(s,node.curve.group_order-s).to_bytes(32,"big")


def transaction(sender, node, selected, seq):
    key,_ = key_bytes(node)
    info = msg(1,key)+msg(2,mode(node,selected))+num(3,seq)
    fee = msg(1,msg(1,b"utia")+msg(2,b"1200"))+num(2,300000)
    raw = msg(1,msg(1,send(sender,B,25)))+msg(2,msg(1,info)+msg(2,fee))
    data = subprocess.check_output([TARGET/"sign_oracle","--amino"],input=frame(msg(1,raw+msg(3))))
    docs = {1:raw+msg(3,b"bank-test")+num(4,12),127:dict(fields(next(frames(data))))[1]}
    return raw+msg(3,signature(node,selected,docs))


def check(node, groups):
    sender = bech32(hashlib.sha256(key_bytes(node)[1]).digest()[:20])
    initial = start(sender)
    items = [initial]
    for h, selected in enumerate(groups,1):
        tx = transaction(sender,node,selected,h+6)
        if h==1:
            bad = tx[:-1]+bytes([tx[-1]^1])
            short = transaction(sender,node,{0:selected[0]},7)
            failures = [initial,block(1,bad,short,tx),msg(11)]
        items.extend([block(h,tx),msg(11)])
    stream = b"".join(map(frame,items))
    cmd = [TARGET/"bank_oracle","--signed","--gas"]
    roots = subprocess.check_output(cmd,input=stream)
    expected = list(frames(subprocess.check_output(cmd+["--events","--full-result"],input=stream)))
    results = execute(items)
    commits = [dict(fields(v))[5] for k,v in results if k==21]
    actual = [r for k,v in results if k==21 for t,r in fields(v) if t==2]
    assert len(actual)==len(expected)==len(groups)
    for i,(got,want) in enumerate(zip(actual,expected)):
        assert got==want,(i,dict(fields(got)).get(3),dict(fields(got)).get(6),dict(fields(want)).get(6))
    assert b"".join(commits)==roots
    body = execute(failures)[1][1]
    first,second,valid = [v for t,v in fields(body) if t==2]
    assert dict(fields(first))[1] and dict(fields(second))[1]
    assert valid==expected[0] and dict(fields(body))[5]==commits[0]
    print("Matched",len(groups),"threshold transactions and rejected invalid and insufficient signatures")


if __name__=="__main__":
    keys = [ec.generate_private_key(ec.SECP256K1()) for _ in range(5)]
    check((2,keys[:3]),[{0:1,2:1},{0:127,1:127},{0:1,1:127,2:1}])
    check((2,[(2,keys[:3]),*keys[3:]]),[{0:{0:1,2:127},2:1},{1:127,2:127}])
