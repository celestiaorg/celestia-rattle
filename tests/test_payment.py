"""Compare x/blob validation with the actual Rust transaction decoder."""
import os
from pathlib import Path
import struct
import subprocess
import unittest

from test import cli, HERE
from protocol import msg, fields, frame, uint, num
from test_bank import A, tx, run, genesis, block


def sample(n=479, version=0, namespace=300, declared=None, signer=None):
    ns=namespace.to_bytes(29,"big")
    data=b"A"*n
    addr=bytes.fromhex("84ebd1bdf6aae651dcea9ccc60487daae83e87cd") if version else b""
    if signer is not None:
        addr=signer
    encoded=cli("blob",ns.hex(),version,addr.hex(),data=data)
    digest=cli("commit",64,data=encoded)
    pfb=msg(1,A)+msg(2,ns)+msg(3,uint(n if declared is None else declared))+msg(4,digest)+msg(8,uint(version))
    sdk=tx(msg(1,b"/celestia.blob.v1.MsgPayForBlobs")+msg(2,pfb))
    blob=msg(1,ns[1:])+msg(2,data)
    if version:
        blob+=num(3,version)+msg(5,addr)
    return msg(1,sdk)+msg(2,blob)+msg(3,b"BLOB")


class Payment(unittest.TestCase):
    def test_gas(self):
        for n,v,count in [(478,0,1),(479,0,2),(458,1,1),(459,1,2),(941,1,3)]:
            gas=4096*count
            self.assertEqual(cli("pfb",data=sample(n,v)),f"{gas} {gas+75700}\n".encode())

    def test_bad_payments(self):
        valid=sample()
        for raw in [sample(namespace=9),sample(declared=1),sample(version=1,signer=b"x"*20),
                    valid.replace(b"A"*479,b"B"*479),valid+num(9,1),valid[:-1]]:
            cli("pfb",data=raw,invalid=True)

    def test_deliver(self):
        p=sample()
        result=run([genesis(),block(1,p),msg(11)])
        self.assertEqual(dict(fields(dict(fields(result[1][1]))[2]))[6],8192)


def recorded(path):
    raw=path.read_bytes()
    pos=0
    while pos<len(raw):
        _,direction,n=struct.unpack_from("<IBI",raw,pos)
        pos+=9
        request=raw[pos:pos+n]
        pos+=n
        if direction==0:
            kind,body=next(fields(request))
            if kind==17:
                for k,tx in fields(body):
                    if k==1 and tx.endswith(b"\x1a\x04BLOB"):
                        yield tx


if __name__=="__main__":
    root=Path(os.getenv("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/devnet"
    txs=list(dict.fromkeys(t for scenario in ("blob","v9-blob") for t in recorded(root/scenario/"abci.rec")))
    assert txs
    # Change the last byte of the last attached blob, preserving the wrapper.
    cases=txs+[t[:-7]+bytes([t[-7]^1])+t[-6:] for t in txs]
    stream=b"".join(frame(msg(8,msg(1,t))) for t in cases)
    expected=subprocess.check_output([HERE.parent/"target/pfb_oracle"],input=stream).splitlines()
    assert len(expected)==len(cases)
    for i,(tx,answer) in enumerate(zip(cases,expected)):
        invalid=answer==b"invalid"
        assert invalid==(i>=len(txs)),i
        actual=cli("pfb",data=tx,invalid=invalid)
        if not invalid:
            assert actual.strip()==answer,(i,answer,actual)
    print(f"Matched Rust validation and gas for {len(txs)} recorded and {len(txs)} altered blob transactions")

    from protocol import oracle
    events=0
    for scenario in ("blob","v9-blob"):
        raw=(root/scenario/"abci.rec").read_bytes()
        payments={dict(fields(tx))[1]:tx for tx in recorded(root/scenario/"abci.rec")}
        for req,resp,_ in oracle(raw,True):
            kind,body=next(fields(req))
            if kind!=20:
                continue
            results=[v for k,v in fields(next(fields(resp))[1]) if k==2]
            sdk=[v for k,v in fields(body) if k==1]
            for inner,result in zip(sdk,results):
                if inner not in payments:
                    continue
                delivered=run([genesis(),block(1,inner)])[1][1]
                simulated=dict(fields(delivered))[2]
                actual=[v for k,v in fields(simulated) if k==7]
                expected=[v for k,v in fields(result) if k==7]
                assert actual==expected[-2:], (actual,expected[-2:])
                assert dict(fields(simulated))[2]==dict(fields(result))[2]
                events+=1
    assert events>0
    print(f"Matched {events} blob message response and event pairs from Rust FinalizeBlock")
