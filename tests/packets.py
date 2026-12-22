"""Offline MConnection packet and fragmentation interoperability."""
from commit_vectors import root,json
from test import cli
from protocol import frame,msg,num
from test_state import uint


def packet(ch,data,eof=True):
    body=(num(1,ch) if ch else b"")+(num(2,1) if eof else b"")+(msg(3,data) if data else b"")
    return frame(msg(3,body))


def main():
    v=json.loads((root/"p2p/go-vectors.json").read_text())
    packets=b"".join(bytes.fromhex(c["delimited"]) for c in v["packets"])
    assert cli("packets","canonical",1024,data=packets)==packets
    for c in v["mconnection"]:
        size=c["max_payload"]
        raw=bytes.fromhex(c["wire"])
        def stream(key):
            return b"".join(packet(c["channel_id"],bytes.fromhex(x)) for x in c[key])
        assert cli("packets","size",size)==uint(c["max_packet_msg_size"])
        assert cli("packets","encode",size,data=stream("msgs"))==raw,c["name"]
        assert cli("packets","decode",size,data=raw)==stream("received_by_peer"),c["name"]
    ping=frame(msg(1))
    a=packet(1,b"ab",False)
    b=packet(2,b"x")
    assert cli("packets","decode",2,data=a+ping+b+packet(1,b"c"))==ping+b+packet(1,b"abc")
    for raw in (a,packet(256,b""),packet(2,b"abc"),frame(msg(4)),ping+b[:-1]):
        cli("packets","decode",2,data=raw,invalid=True)
    print(len(v["packets"]),"packet encodings and",len(v["mconnection"]),"MConnection streams matched")


if __name__=="__main__":
    main()
