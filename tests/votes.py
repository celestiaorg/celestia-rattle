"""Compare validation, signing bytes, signature outcomes and commit conversions."""
from commit_vectors import corpus,run
from protocol import num,msg

v=corpus("ctypes/votes")
errors=[]


def encode(c):
    return (msg(1,c["chain_id"].encode())+msg(2,bytes.fromhex(c["proto"]))+
            num(3,"verify_ok" in c)+msg(4,bytes.fromhex(c.get("pub_key",""))))


for kind in ("votes","proposals"):
    for i,(c,d) in enumerate(run("votes",v[kind],encode)):
        for tag,k in [(1,"validate_err"),(2,"from_proto_err"),(8,"ensure_ext_err")]:
            if k in c and c[k]!=d.get(tag,b"").decode():
                errors.append((kind,i,k,c[k][:70],d.get(tag,b"")[:70]))
        for tag,k in [(3,"sign_bytes"),(5,"ext_sign_bytes"),(9,"commit_sig"),(10,"ext_commit_sig")]:
            if k not in c:continue
            expected=None if c[k].startswith("PANIC") else bytes.fromhex(c[k])
            if d.get(tag)!=expected:errors.append((kind,i,k))
        if c.get("pub_key"):
            for tag,k in [(4,"verify_err"),(6,"verify_ext_err"),(7,"verify_both_err")]:
                if k in c and bool(d.get(tag))!=(not c[k]):errors.append((kind,i,k,c[k][:48]))
            if "verify_ok" in c and c["verify_ok"]!=bool(d.get(4)):errors.append((kind,i,"verify_ok"))
assert not errors,(len(errors),errors[:6])
print(len(v["votes"]),"votes and",len(v["proposals"]),"proposals matched")
