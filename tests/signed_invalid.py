"""Inject invalid signatures before a recorded valid transaction in both ABCI phases."""
import subprocess
from protocol import fields, frame, frames, msg, oracle
from signed_check import TARGET
from signed_replay import ROOT, values


def requests(net):
    for req, _, _ in oracle((ROOT/net/"abci.rec").read_bytes(), True):
        k,v = next(fields(req))
        if k not in (5,11,20):
            continue
        if k == 20 and values(v,1):
            tx = values(v,1)[0]
            sig = dict(fields(tx))[3]
            assert tx.endswith(msg(3,sig)) and len(sig)==64
            raw = tx[:-len(msg(3,sig))]
            bad = [raw+msg(3,b"s"*64), raw+msg(3,b"s"), raw+msg(3), raw, tx+msg(3,sig)]
            for t in bad+[tx]:
                yield msg(8,msg(1,t))
            yield msg(20,b"".join(msg(1,t) for t in bad)+v)
            yield msg(11)
            return
        yield req
    raise AssertionError("missing transaction")


def check(net):
    stream = b"".join(map(frame,requests(net)))
    actual = frames(subprocess.check_output([TARGET/"celestia-signed","abci-signed"],input=stream))
    for i,(got,(_,ref,_)) in enumerate(zip(actual,oracle(stream),strict=True)):
        if got != ref:
            pos = next((j for j,(a,b) in enumerate(zip(got,ref)) if a!=b),min(len(got),len(ref)))
            raise AssertionError((net,i,pos,got[pos:pos+95],ref[pos:pos+95]))
    print(net,"invalid signatures and recovery matched")


if __name__ == "__main__":
    for name in ("cli","staking","v9-vesting","vesting","blob","utf8","v9-utf8"):
        check(name)
