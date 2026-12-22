"""Exercise the history reader with independent SDK and mainnet fixtures."""
from commit_vectors import corpus,root,json
from test import cli,fixture
from test_state import mount,batch
from protocol import frame,frames,msg,num,fields


def query(history,requests):
    data=frame(history)+b"".join(map(frame,requests))
    return list(frames(cli("state-query",data=data)))


def historical():
    for v in (corpus("m2-integration/replay-state"),json.loads((root/"m2-integration/state-diffs.json").read_text())):
        for c in v["cases"]:
            names=sorted(c["mounts"])
            history=mount(names)
            queries=[]
            expected=[]
            for b in c["blocks"]:
                changes=[(names.index(w["store_name"]),bytes.fromhex(w["key_hex"]),
                          bytes.fromhex(w["value_hex"]) if w["action"]=="set" else None) for w in b["mutations"]]
                history+=batch(b["height"],changes)
                for s in b["store_infos"]:
                    queries.append(num(1,b["height"])+msg(2,s["name"].encode()))
                    expected.append((b["app_hash_hex"],s["hash_hex"]))
            for raw,want in zip(query(history,queries),expected,strict=True):
                d=dict(fields(raw))
                assert (d[1].hex(),d[2].hex())==want,(c["label"],want)
            print(c["label"],len(expected),"historical roots matched")


def ranges():
    for c in json.loads((root/"iavl/iterators.json").read_text())["cases"]:
        def pairs(group):
            return [(bytes.fromhex(p["key_hex"]),bytes.fromhex(p["value_hex"])) for p in group["entries"]]
        v=c["tree_version"]
        history=mount(["a"])+batch(v,[(0,k,x) for k,x in pairs(c)])+batch(v+1,[(0,b"a",None)])
        qs=[]
        for r in c["ranges"]:
            q=num(1,v)+msg(2,b"a")+num(5,int(not r["ascending"]))
            for tag,k in [(3,"start_hex"),(4,"end_hex")]:
                if k in r:q+=msg(tag,bytes.fromhex(r[k]))
            qs.append(q)
        for raw,r in zip(query(history,qs),c["ranges"],strict=True):
            assert dict(fields(raw))[2].hex()==c["root_hash_hex"]
            assert [p for k,p in fields(raw) if k==5]==[msg(1,k)+msg(2,x) for k,x in pairs(r)],r["label"]
        print(len(qs),"bounded iterators matched")


def proofs():
    cases=fixture("iavl-proofs")["cases"]
    history=mount(["bank"])+batch(1,[(0,bytes([n]),bytes([n])) for n in bytes.fromhex("0a112e32507299a1e4f7")])
    history+=batch(2,[(0,b"\x0a",None),(0,b"\x0b",b"later")])
    qs=[num(1,1)+msg(2,b"bank")+msg(6,bytes.fromhex(c["key_hex"])) for c in cases]
    for raw,c in zip(query(history,qs),cases,strict=True):
        d=dict(fields(raw))
        assert d[2].hex()==c["root_hash_hex"]
        assert d.get(3)==(bytes.fromhex(c["value_hex"]) if "value_hex" in c else None)
        assert dict(fields(next(fields(d[4]))[1]))[3].hex()==c["proof_proto_hex"]
    for bad in (num(1,3)+msg(2,b"bank"),qs[0]+msg(3,b"a"),num(1,1)+msg(2,b"unknown")):
        cli("state-query",data=frame(history)+frame(qs[0])+frame(bad),invalid=True)
    print(len(qs),"historical proofs matched")


if __name__=="__main__":
    historical()
    ranges()
    proofs()
