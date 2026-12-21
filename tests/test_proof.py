"""Check historical ABCI queries against the Go vectors and Rust app."""
from pathlib import Path
import os
import unittest
from protocol import frame, msg, num, fields, oracle
from test import fixture
from test_abci import transcript


def batch(store, items):
    return frame(store)+frame(b"".join(frame(k)+b"\x01"+frame(v) for k,v in items))


def query(key,height=2):
    return msg(6,msg(1,key)+msg(2,b"/store/bank/key")+num(3,height)+num(4,1))


def queries(writes,keys):
    requests = [(msg(5),b""),(msg(20,num(5,1)),writes),(msg(11),b""),
                (msg(20,num(5,2)),b""),(msg(11),b""),
                (msg(20,num(5,3)),batch(b"bank",[(b"new",b"changed")])),(msg(11),b"")]
    replies = transcript(requests+[(query(key),b"") for key in keys])
    proofs = []
    for tag,response in replies[7:]:
        assert tag == 7, response
        ops = [dict(fields(op)) for _,op in fields(response[8])]
        assert [o[1] for o in ops] == [b"ics23:iavl", b"ics23:simple"]
        proofs.append(ops)
    return replies[3][1][5],proofs


class Proofs(unittest.TestCase):
    def test_iavl(self):
        values = [bytes([n]) for n in bytes.fromhex("0a112e32507299a1e4f7")]
        cases = fixture("iavl-proofs")["cases"]
        _,proofs = queries(batch(b"bank",zip(values,values)),[bytes.fromhex(c["key_hex"]) for c in cases])
        for c,(proof,store) in zip(cases,proofs):
            self.assertEqual(proof[3].hex(),c["proof_proto_hex"],c["label"])

    def test_multistore(self):
        c = fixture("store-proofs")["cases"][0]
        changes = batch(b"auth",[(b"account/alice",b"1")])
        changes += batch(b"bank",[(b"balance/alice",b"10"),(b"balance/bob",b"4")])
        root,proofs = queries(changes,[b"balance/alice"])
        self.assertEqual(root.hex(),c["app_hash_hex"])
        for kind,op in zip(("iavl","store"),proofs[0]):
            self.assertEqual(op[3].hex(),c[kind+"_proof_op_data_hex"])


if __name__=="__main__":
    path = Path(os.getenv("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/devnet/empty/abci.rec"
    reqs = [req for req,_,_ in oracle(path.read_bytes(),True)]
    # The in-memory reference prunes old versions on Commit. Ask it at
    # each height, then query those same historical roots in Rattle.
    probes = []
    stream = []
    height = 0
    for req in reqs:
        stream.append(req)
        if next(fields(req))[0] == 11:
            height += 1
            if height in (2,5,19,20):
                for key in (b"\0utia",b"\1",b"\xff"):
                    probe = query(key,height)
                    stream.append(probe)
                    probes.append(probe)
    records = oracle(b"".join(frame(r) for r in stream))
    inputs = []
    for request,response,delta in records:
        kind = next(fields(request))[0]
        if kind==6: continue
        if kind==20:
            pending=len(inputs)
        if kind==11:
            inputs[pending]=(inputs[pending][0],delta)
        inputs.append((request,b""))
    expected = [r for r in records if r[0] in probes]
    actual = transcript(inputs+[(p,b"") for p in probes])[-len(probes):]
    assert len(actual)==len(expected)==12
    for (_,answer,_),result in zip(expected,actual):
        kind,body=next(fields(answer))
        assert kind==7 and 8 in dict(fields(body))
        assert (kind,dict(fields(body)))==result
    print(f"Matched {len(probes)} historical queries including both ICS-23 proof operations")
