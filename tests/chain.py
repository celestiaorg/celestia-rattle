"""Audit recorded FinalizeBlock inputs with matched proposals and no SDK deltas."""
import subprocess
import sys
from protocol import frame,frames,fields,oracle,msg
from standalone import NETWORKS
from signed_replay import ROOT
from signed_check import TARGET


def check(net,records):
    inputs=[]
    expected=[]
    proposals={}
    invalid=None
    for r,a,_ in records:
        tag=next(fields(r))[0]
        if tag==17:
            proposals[dict(fields(next(fields(r))[1]))[4]]=(r,a)
        if tag not in (5,20,11):continue
        if next(fields(a))[0]==1:
            assert net=="upgrade"
            break
        if tag==20:
            m=dict(fields(next(fields(r))[1]))
            if net=="evidence" and m[5]==20:
                invalid=inputs+[proposals[m[4]][0],r]
                break
            if 20 not in m:
                assert net in ("ibc-edge","ibc-upgrades")
                invalid=inputs+[msg(17),r]
                break
            p,answer=proposals[m[4]]
            inputs.append(p)
            expected.append(answer)
        if tag!=11:inputs.append(r)
        expected.append(a)
    command=[TARGET/"celestia-signed","abci-audit"]
    result=subprocess.run(command,input=b"".join(map(frame,inputs)),capture_output=True)
    assert result.returncode==0,(net,result.stderr)
    for i,(actual,wanted) in enumerate(zip(frames(result.stdout),expected,strict=True)):
        assert actual==wanted,(net,i)
    if invalid:
        bad=subprocess.run(command,input=b"".join(map(frame,invalid)),capture_output=True)
        why=b"proposal metadata mismatch" if net=="evidence" else b"missing consensus header"
        assert bad.returncode==2 and why in bad.stderr and not bad.stdout,(net,bad.stderr)
    if net=="blob":
        # Change a transaction while retaining the original header.
        for i,r in enumerate(inputs):
            tag,body=next(fields(r))
            if tag==20 and 1 in dict(fields(body)):
                raw=b"".join(map(frame,inputs[:i]+[msg(20,body+msg(1,b"extra"))]))
                bad=subprocess.run(command,input=raw,capture_output=True)
                assert bad.returncode==2 and b"transaction count mismatch" in bad.stderr and not bad.stdout
                break
        else:raise AssertionError("no transactions")
        # Change only the first attached blob. The delivered transaction
        # and all three copies of the data commitment remain untouched.
        for i,r in enumerate(inputs):
            tag,body=next(fields(r))
            if tag!=17:continue
            wrapper=next((v for k,v in fields(body) if k==1 and dict(fields(v)).get(3)==b"BLOB"),None)
            if not wrapper:continue
            payload=dict(fields(dict(fields(wrapper))[2]))[2]
            altered=payload[:-1]+bytes([payload[-1]^1])
            bad_request=r.replace(wrapper,wrapper.replace(payload,altered,1),1)
            raw=b"".join(map(frame,inputs[:i]+[bad_request,inputs[i+1]]))
            bad=subprocess.run(command,input=raw,capture_output=True)
            assert bad.returncode==2 and b"wrong data root" in bad.stderr and not bad.stdout,bad.stderr
            break
        else:raise AssertionError("no blob payload")
    print(net,(len(inputs)-1)//2,"audited commits")


if __name__=="__main__":
    for net in sys.argv[1:] or NETWORKS:
        check(net,oracle((ROOT/net/"abci.rec").read_bytes(),True))
