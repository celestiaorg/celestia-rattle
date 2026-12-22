"""Tendermint conformance corpus and independently signed commit checks."""
from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import check_output, run
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import frame, msg, num

root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs")) / "conformance/fixtures/tendermint-types"
exe = "target/celestia-signed"


def corpus(name):
    return json.loads((root / (name+".json")).read_text())


def check(kind, raw, *args):
    return check_output([exe,"consensus",kind,*args],input=raw)


for c in corpus("malformed")["cases"]:
    result = run([exe,"consensus",c["kind"]],input=bytes.fromhex(c["proto_hex"]),capture_output=True)
    assert result.returncode == 2 and result.stderr.decode().strip()==c["expected_error"], (c["label"],result)

for c in corpus("headers")["cases"]:
    assert check("header",bytes.fromhex(c["header_proto_hex"])).hex()==c["header_hash_hex"]
for c in corpus("commits")["cases"]:
    raw=bytes.fromhex(c["commit_proto_hex"])
    assert check("commit",raw).hex()==c["commit_hash_hex"]
    assert check("commit-vote",raw,c["chain_id"],"0").hex()==c["vote_sign_bytes_hex"]

v=corpus("validators")
members=[]
for c in v["cases"]:
    key=bytes.fromhex(c["public_key_hex"])
    address=sha256(key).digest()[:20]
    assert address.hex()==c["address_hex"]
    raw=msg(1,address)+msg(2,msg(1,key))+num(3,c["voting_power"])+num(4,c["proposer_priority"]%2**64)
    assert check("validator",raw).hex()==c["validator_bytes_hex"]
    members.append(raw)
vs=b"".join(msg(1,v) for v in members)+msg(2,members[0])
assert check("validator_set",vs).hex()==v["set"]["validator_set_hash_hex"]

chain="voting-power"
keys=[Ed25519PrivateKey.generate() for _ in range(4)]
pks=[k.public_key().public_bytes_raw() for k in keys]
addresses=[sha256(k).digest()[:20] for k in pks]
members=[msg(1,a)+msg(2,msg(1,k))+num(3,p) for a,k,p in zip(addresses,pks,[4,2,2,1])]
vs=b"".join(msg(1,v) for v in members)+msg(2,members[0])
trusted=check("validator_set",vs).hex()
bid=msg(1,b"b"*32)+msg(2,num(1,2)+msg(2,b"a"*32))
time=num(1,1700000000)
for flags,accept in [([2,2,2,2],True),([2,2,1,2],True),([2,2,3,2],True),
                     ([2,2,3,1],False),([3,2,2,2],False)]:
    commit=num(1,10)+num(2,1)+msg(3,bid)
    for flag,address,key in zip(flags,addresses,keys):
        sig=num(1,flag)
        if flag!=1:
            doc=b"\x08\x02\x11"+(10).to_bytes(8,"little")+b"\x19"+(1).to_bytes(8,"little")
            doc+=(msg(4,bid) if flag==2 else b"")+msg(5,time)+msg(6,chain.encode())
            sig+=msg(2,address)+msg(3,time)+msg(4,key.sign(frame(doc)))
        commit+=msg(4,sig)
    req=msg(1,vs)+msg(2,commit)+num(3,10)+msg(4,bid)
    cmd=[exe,"verify-commit",chain,trusted]
    result=run(cmd,input=req,capture_output=True)
    assert (result.returncode==0)==accept, result
    if accept:
        assert result.stdout==check("commit",commit)
        for wrong in [cmd[:-1]+["00"*32],cmd[:2]+["wrong",trusted]]:
            assert run(wrong,input=req,capture_output=True).returncode==2
        assert run(cmd,input=req[:-1]+b"z",capture_output=True).returncode==2
    else:
        assert b"insufficient voting power" in result.stderr
print("Tendermint headers, commits, validators, 21 malformed vectors and signed quorum cases matched")
