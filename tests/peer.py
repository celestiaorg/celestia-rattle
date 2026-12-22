"""Offline peer metadata and directed channel compatibility."""
from commit_vectors import root,json
from test import cli
from protocol import frame,frames,msg,fields


def check(mode,cases,encode):
    raw=b"".join(frame(encode(c)) for c in cases)
    return zip(cases,frames(cli("peer",mode,data=raw)),strict=True)


def main():
    v=json.loads((root/"p2p/go-vectors.json").read_text())
    for c,r in check("address",v["net_address"],lambda c:c["input"].encode()):
        d=dict(fields(r))
        assert bool(d.get(7))==c["err"],(c,d)
        if c["err"]: continue
        assert d[1].decode()==c["string"] and d[2].decode()==c["dial_string"],(c,d)
        assert [bool(d.get(k)) for k in (3,4,5)]==[c["valid"],c["routable"],c["local"]],c
        assert d[6].hex()==c["proto"],c
    peers={c["name"]:bytes.fromhex(c["proto"]) for c in v["node_info"]}
    def encode(c):
        return msg(1,peers[c["name"]])+b"".join(msg(2,peers[x["other"]]) for x in c["compat"])
    count=0
    for c,r in check("info",v["node_info"],encode):
        d=dict(fields(r))
        assert frame(d[1]).hex()==c["delimited"] and d[1].hex()==c["proto"]
        assert d[2].decode()==c["validate_err"],(c["name"],d[2],c["validate_err"])
        for x,e in zip(c["compat"],(e for k,e in fields(r) if k==3),strict=True):
            assert e.decode()==x["err"],(c["name"],x,e)
            count+=1
    print(len(v["net_address"]),"addresses,",len(peers),"node records,",count,"compatibility checks matched")


if __name__=="__main__":
    main()
