"""Decode reference blocks and check positions and signed devnet commits."""
from hashlib import sha256
from subprocess import check_output
from commit_vectors import corpus,exe,run,request
from protocol import frame,frames,msg,num,fields


def sample(s):
    if not s.startswith("P:"):
        return bytes.fromhex(s)
    _,length,seed=s.split(":")
    pattern=bytes((i*31+int(seed)*7)%251 for i in range(251))
    return (pattern*(int(length)//251+1))[:int(length)]


def build(c):
    if c.get("block_full"):
        return bytes.fromhex(c["block_full"])
    block=dict(fields(bytes.fromhex(c["block_no_txs"])))
    block[2]=b"".join(msg(1,sample(t)) for t in c["txs"] or [])+block[2]
    raw=b"".join(msg(k,v) for k,v in block.items())
    assert sha256(raw).hexdigest()==c["block_sha"]
    return raw


def blocks(cases,encode):
    raw=b"".join(frame(encode(c)) for c in cases)
    replies=check_output([exe,"consensus","blocks"],input=raw)
    for c,reply in zip(cases,frames(replies),strict=True):
        data=list(fields(reply))
        positions=[list(dict(fields(p)).values()) for k,p in data if k==8]
        txs=[p.hex() for k,p in data if k==9]
        yield c,dict(data),positions,txs


def synthetic():
    errors=[]
    cases=corpus("ctypes/blocks")["cases"]
    for i,(c,b,positions,_) in enumerate(blocks(cases,build)):
        if b.get(1,b"").decode()!=c["from_proto_err"]:
            errors.append((i,c["label"],b.get(1,b"")[:45],c["from_proto_err"][:45]))
        elif not c["from_proto_err"]:
            for tag,name in [(2,"hash"),(3,"size"),(4,"parts_total"),(5,"parts_hash"),(6,"small_total"),
                             (7,"small_hash"),(10,"reencode_sha"),(11,"data_hash"),(12,"evidence_hash"),(13,"commit_hash")]:
                value=b.get(tag,b"")
                if isinstance(value,bytes):value=value.hex()
                if value!=c[name]:errors.append((i,c["label"],name))
            if positions!=(c["tx_pos"] or []):errors.append((i,"positions"))
    assert not errors,(len(errors),errors[:5])
    print(len(cases),"block vectors matched")


def real():
    cases=[]
    for name in ("empty","blob"):
        cases.extend(corpus("ctypes/real-blocks-"+name)["blocks"])
    commits=[]
    for c,b,pos,txs in blocks(cases,lambda c:bytes.fromhex(c["block"])):
        assert 1 not in b,(c["height"],b.get(1))
        assert b[2].hex()==c["block_id_hash"] and b[4]==c["parts_total"] and b[5].hex()==c["parts_hash"]
        assert pos==(c["tx_pos"] or []) and txs==(c["tx_hashes"] or [])
        header=dict(fields(dict(fields(bytes.fromhex(c["block"])))[1]))
        for tag,key in [(8,"vals"),(9,"next_vals"),(10,"params")]:
            if c[key]:
                assert check_output([exe,"consensus","params" if tag==10 else "validator_set"],
                                    input=bytes.fromhex(c[key]))==header[tag]
        if c["commit"]:
            bid=msg(1,b[2])+msg(2,num(1,b[4])+msg(2,b[5]))
            payload=msg(1,bytes.fromhex(c["block"]))+msg(2,bytes.fromhex(c["vals"]))+msg(3,bytes.fromhex(c["commit"]))
            cmd=[exe,"verify-block",header[2].decode(),header[8].hex(),str(c["height"])]
            assert check_output(cmd,input=payload)==bid
            commits.append(dict(c,block_id=bid.hex(),trust_vals=c["vals"],chain_id=header[2].decode(),trust_num=1,trust_den=3))
    for c,r in run("commits",commits,request):
        for tag,name in [(3,"verify"),(4,"verify_light"),(6,"trusting")]:
            assert bool(r.get(tag))==(not c[name])
    print(len(cases),"recorded blocks and",len(commits),"commits matched")




def mismatched_square():
    """Sign a complete part set containing data that disagrees with its DA root."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from subprocess import run as invoke
    c=corpus("ctypes/real-blocks-empty")["blocks"][0]
    block=dict(fields(bytes.fromhex(c["block"])))
    header=dict(fields(block[1]))
    key=Ed25519PrivateKey.generate()
    pk=key.public_key().public_bytes_raw()
    addr=sha256(pk).digest()[:20]
    validator=msg(1,addr)+msg(2,msg(1,pk))+num(3,10)
    validators=msg(1,validator)+msg(2,validator)
    header[8]=check_output([exe,"consensus","validator_set"],input=validators)
    cmd=[exe,"verify-block",header[2].decode(),header[8].hex(),"1"]
    for matching in (True,False):
        if not matching:
            header[7]=bytes(32)
            block[2]=num(5,1)+msg(6,header[7])
        block[1]=b"".join((msg if isinstance(v,bytes) else num)(k,v) for k,v in header.items())
        raw=b"".join(msg(k,v) for k,v in block.items())
        root=check_output([exe,"consensus","header"],input=block[1])
        assert len(raw)<65536
        bid=msg(1,root)+msg(2,num(1,1)+msg(2,sha256(b"\x00"+raw).digest()))
        doc=b"\x08\x02\x11"+(1).to_bytes(8,"little")+msg(4,bid)+msg(5,header[4])+msg(6,header[2])
        sig=num(1,2)+msg(2,addr)+msg(3,header[4])+msg(4,key.sign(frame(doc)))
        commit=num(1,1)+msg(3,bid)+msg(4,sig)
        request=msg(1,raw)+msg(2,validators)+msg(3,commit)
        answer=invoke(cmd,input=request,capture_output=True)
        if matching:
            assert answer.returncode==0 and answer.stdout==bid,answer
        else:
            assert answer.returncode==2 and b"data availability" in answer.stderr,answer


if __name__=="__main__":
    real()
    synthetic()
    mismatched_square()
