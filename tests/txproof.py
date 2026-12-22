"""Check consensus transaction and deterministic ABCI result proofs."""
import subprocess
from commit_vectors import corpus,exe
from protocol import frame,frames,msg,num,fields

v=corpus("ctypes/txs")
corpus_txs=[bytes.fromhex(c["tx"]) for c in v["txs"]]


def batch(kind,requests):
    stream=b"".join(map(frame,requests))
    out=subprocess.check_output([exe,"consensus",kind],input=stream)
    return [list(fields(record)) for record in frames(out)]


def encode(txs,limit):
    return b"".join(msg(1,tx) for tx in txs)+num(2,limit%(1<<64))


replies=batch("txs",[encode([t],len(t)+16) for t in corpus_txs])
errors=[]
for i,(r,c) in enumerate(zip(replies,v["txs"],strict=True)):
    details=dict(fields(dict(r)[3]))
    if details[1].hex()!=c["hash"] or c["key"]!=c["hash"] or details.get(2,0)!=(c["is_index"]+2*c["is_blob"]):
        errors.append((i,c["is_index"],c["is_blob"],details.get(2,0)))
assert not errors,(len(errors),errors[:10])

requests=[encode((corpus_txs[i] for i in c["txs"] or []),c["max_bytes"]) for c in v["lists"]]
checked=set()
for i,(c,r) in enumerate(zip(v["lists"],batch("txs",requests),strict=True)):
    d=dict(r)
    assert d[1].hex()==c["hash"] and d.get(4,0)==c["proto_size"]
    assert d.get(5,b"").decode()==c["validate_err"]
    proofs=[b for k,b in r if k==2]
    assert [p.hex() for p in proofs]==(c["proofs"] or []),i
    if proofs and len(proofs) not in checked:
        checked.add(len(proofs))
        cmd=[exe,"consensus","tx-proof",c["hash"]]
        for p,idx in zip(proofs,c["txs"]):
            assert subprocess.check_output(cmd,input=p).hex()==v["txs"][idx]["hash"]
            bad=p[:-1]+bytes([p[-1]^1])
            assert subprocess.run(cmd,input=bad,capture_output=True).returncode==2

results=[b"".join(msg(1,bytes.fromhex(t)) for t in c["results"] or []) for c in v["results"]]
for c,r in zip(v["results"],batch("results",results),strict=True):
    assert dict(r)[1].hex()==c["hash"]
    assert [p.hex() for k,p in r if k==2]==(c["proofs"] or [])
print(len(replies),"transactions,",len(requests),"lists and",len(results),"result sets matched")
