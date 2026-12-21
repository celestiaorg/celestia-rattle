"""Replay supported signed and empty blocks without any reference mutations."""
import os
from pathlib import Path
import subprocess
import sys
from protocol import fields, frame, frames, oracle, HERE

METERED={b"/cosmos.bank.v1beta1.MsgSend",b"/cosmos.bank.v1beta1.MsgMultiSend",
          b"/celestia.blob.v1.MsgPayForBlobs",
       b"/celestia.valaddr.v1.MsgSetFibreProviderInfo",
       b"/celestia.fibre.v1.MsgDepositToEscrow", b"/celestia.fibre.v1.MsgRequestWithdrawal"}

OTHER={
       b"/cosmos.slashing.v1beta1.MsgUnjail",b"/cosmos.staking.v1beta1.MsgDelegate", b"/cosmos.staking.v1beta1.MsgUndelegate",
         b"/cosmos.distribution.v1beta1.MsgWithdrawDelegatorReward",
         b"/cosmos.distribution.v1beta1.MsgWithdrawValidatorCommission",
         b"/cosmos.distribution.v1beta1.MsgSetWithdrawAddress"}


def eligible(body):
    full=True
    txs=[tx for tag,tx in fields(body) if tag==1]
    if dict(fields(body))[5]<=1 or any(k==3 for k,_ in fields(body)):
        return False
    try:
        for raw in txs:
            tx=dict(fields(raw))
            msgs=[dict(fields(m))[1] for k,m in fields(tx[1]) if k==1]
            if not msgs or not set(msgs)<=METERED|OTHER:
                return False
            full &= set(msgs)<=METERED
            if sum(k == 1 for k, _ in fields(tx[2])) != 1:
                return False
            auth=dict(fields(tx[2]))
            fee=dict(fields(auth[2]))
            if fee.get(4) or any(dict(fields(v))[1]!=b"utia" for k,v in fields(auth[2]) if k==1):
                return False
            signer=dict(fields(auth[1]))
            if signer.get(2)!=b"\x0a\x02\x08\x01":
                return False
    except (ValueError,KeyError,StopIteration,RuntimeError):
        return False
    return 3 if not txs else (1 if full else 2)


def unrelated_writes(delta):
    it=frames(delta)
    for store,writes in zip(it,it):
        if writes and store not in (b"acc",b"bank",b"distribution",b"staking",b"slashing",b"mint",b"fibre",b"valaddr"):
            return True
    return False


def run(net):
    path=Path(os.getenv("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/devnet"/net/"abci.rec"
    requests=[]
    expected=[]
    for req,answer,delta in oracle(path.read_bytes(),True):
        k,body=next(fields(req))
        if k==5:
            requests.append((req,b""))
        elif k==20:
            pending=(req,answer,eligible(body))
        elif k==11:
            raw,response,selected=pending
            if selected and unrelated_writes(delta):
                selected=False
            expected.append((len(requests),response,selected))
            requests.extend([(raw,b"\0" if selected else delta),(req,b"")])
    stream=b"".join(frame(req)+frame(d) for req,d in requests)
    results=list(frames(subprocess.check_output([HERE.parent/"target/celestia-signed",
                                                 "abci-signed-replay"],input=stream)))
    assert len(results)==len(requests)
    empty=blocks=transactions=metered=0
    for h,(index,answer,selected) in enumerate(expected,1):
        k,v=next(fields(results[index]))
        assert k==21,(net,h,v[:100])
        want=dict(fields(answer))[21]
        if selected:
            empty+=int(selected==3)
            blocks+=int(selected!=3)
            ours=[r for tag,r in fields(v) if tag==2]
            theirs=[r for tag,r in fields(want) if tag==2]
            assert len(ours)==len(theirs)
            for a,b in zip(ours,theirs):
                transactions+=1
                aa,bb=dict(fields(a)),dict(fields(b))
                assert aa.get(1)==bb.get(1),(net,h,aa.get(3),bb.get(3))
                if selected==2:
                    assert [(k,v) for k,v in fields(a) if k!=6]==[(k,v) for k,v in fields(b) if k!=6],(net,h,len(a),len(b))
                    continue
                metered+=1
                assert a==b,(net,h,[(x,aa.get(x),bb.get(x)) for x in (5,6)],len(a),len(b))
        for tag in (3, 4, 5, 6):
            assert [x for k,x in fields(v) if k==tag]==[x for k,x in fields(want) if k==tag],(net,h,selected,tag)
    print(net,len(expected),"commits,",transactions,"signed transactions in",blocks,"blocks and",empty,"empty")
    return transactions,blocks,empty,metered


if __name__=="__main__":
    networks=sys.argv[1:] or ["blob","v9-blob","vesting","v9-exec","authz-feegrant"]
    all_nets=networks==["--all"]
    if all_nets:
        root=Path(os.getenv("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/devnet"
        networks=sorted(path.parent.name for path in root.glob("*/abci.rec"))
    counts=tuple(map(sum, zip(*(run(n) for n in networks))))
    print("Transactions, signed blocks, empty blocks, byte-exact results:", counts)
    if all_nets:
        assert all(n >= minimum for n, minimum in zip(counts, (168, 135, 1410, 111))), counts
