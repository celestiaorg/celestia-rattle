"""Differential light verifier decisions and pinned-header checks."""
from commit_vectors import corpus,run,exe
from protocol import msg,num,fields
import subprocess

modes = ["verify","adjacent","non_adjacent","backwards"]
vectors=corpus("light/verifier")


def request(c):
    return (num(1,modes.index(c["fn"]))+msg(2,bytes.fromhex(c["trusted"]))+
            msg(3,bytes.fromhex(c["untrusted"]))+msg(4,bytes.fromhex(c["trusted_vals"]))+
            num(5,c["trusting_period"])+msg(6,num(1,c["now"]["s"])+num(2,c["now"]["n"]))+
            num(7,c["max_clock_drift"])+num(8,c["trust_num"])+num(9,c["trust_den"]))


def header_id(raw):
    signed=dict(fields(bytes.fromhex(raw)))[1]
    h=dict(fields(signed))[1]
    return subprocess.check_output([exe,"consensus","header"],input=h)


errors=[]
pinned=set()
for i,(c,r) in enumerate(run("light",vectors["cases"],request)):
    assert bool(r.get(2))==c["expired"]
    if bool(r.get(1)) != (not c["err"]):
        errors.append((i,c["fn"],c["label"],c["err"][:40],r.get(3)))
    elif not c["err"] and c["fn"] not in pinned and c["label"].endswith("/valid"):
        anchor=header_id(c["trusted"])
        target=header_id(c["untrusted"])
        cmd=[exe,"verify-light",anchor.hex()]
        assert subprocess.check_output(cmd,input=request(c))==target
        assert subprocess.run(cmd[:2]+["00"*32],input=request(c),capture_output=True).returncode==2
        pinned.add(c["fn"])
assert not errors,(len(errors),errors[:6])
for c,r in run("light",vectors["trust_levels"],lambda c:num(1,4)+num(8,c["num"])+num(9,c["den"])):
    assert r.get(3,b"").decode()==c["err"]
print(len(vectors["cases"]),"light decisions and expiry checks,",len(vectors["trust_levels"]),"trust levels matched",sorted(pinned))
