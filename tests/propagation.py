"""Compare block part coding and proofs to celestia-rs propagation vectors."""
from hashlib import sha256
import json
import os
from pathlib import Path
from subprocess import check_output, run
from protocol import frame, fields, msg, num

root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs"))
vectors = json.loads((root / "conformance/fixtures/consensus/propagation.json").read_text())
exe = "target/celestia-signed"


def sample(seed, size):
    h = seed.encode()
    data = bytearray()
    while len(data)<size:
        h = sha256(h).digest()
        data.extend(h)
    return bytes(data[:size])


def call(*args, data):
    return check_output([exe, *args], input=data)


def reject(*args, data):
    p = run([exe, *args], input=data, capture_output=True)
    assert p.returncode == 2 and not p.stdout


def metadata():
    encoded = next(m["hex"] for m in vectors["messages"] if m["name"] == "compact_block")
    block = bytes.fromhex(encoded)
    args = ["parts-compact", "rs-chain", vectors["pubkey"]]
    document = call(*args, data=block)
    assert document.hex() == vectors["compact_block_raw"]
    assert bytes.fromhex(vectors["compact_block_sign"]) in document
    reject(*args, data=block[:-1]+bytes([block[-1]^1]))
    reject(args[0], "different-chain", args[2], data=block)
    blob = sample("ttp", 65536+5000)
    def tx(start,end):
        return msg(1,num(1,start)+num(2,end)+msg(3,blob[start:end]))
    def parts(ranges):
        response = call("parts-txs", str(len(blob)), data=ranges)
        for _,part in fields(response):
            entry = dict(fields(part))
            yield dict(index=entry.get(1,0),len=len(entry[2]),sha256=sha256(entry[2]).hexdigest())
    right = tx(40000,len(blob))
    assert list(parts(right+tx(0,40000))) == vectors["txs_to_parts"]
    assert [p["index"] for p in parts(right)] == vectors["txs_to_parts_one_tx"]
    assert list(parts(right+tx(0,39999))) == list(parts(right))
    reject("parts-txs", str(len(blob)), data=right+tx(0,40001))
    print("Compact block signature and mempool part assembly matched")


def check():
    metadata()
    leaves = b"".join(sample(f"l{i}", 32) for i in range(5))
    proof = list(fields(call("parts-proofs", data=leaves)))
    assert proof[0][1].hex() == vectors["leaf_root"]
    assert [p.hex() for k,p in proof if k == 2] == vectors["leaf_proofs"]
    for case in vectors["erasure"]:
        seed, n = case["seed"], case["total"]
        raw = sample(seed, case["len"])
        encoded = list(fields(call("parts-encode", data=raw)))
        last, orig, extra = (v for k,v in encoded[:3])
        assert last == case["last_len"]
        assert dict(fields(orig))[1].hex() == case["parts_hash"] == case["decoded_root"]
        assert dict(fields(extra))[1].hex() == case["parity_root"]
        parity = [p for k,p in encoded if k==4]
        assert [sha256(p).hexdigest() for p in parity] == case["parity_sha256"]
        if case.get("leaf_hashes"):
            leaves = [dict(fields(p))[3].hex() for side in (orig,extra) for k,p in fields(side) if k==2]
            assert leaves == case["leaf_hashes"]
        parts = [raw[i:i+65536] for i in range(0,len(raw),65536)] + parity
        subset = b"".join(frame(p if (i<n and i%2==0) or i>=2*n-n//2 else b"")
                          for i,p in enumerate(parts))
        args = ["parts-decode", str(last), case["parts_hash"], case["parity_root"]]
        assert call(*args, data=subset)==raw
        if n in (3,129):
            reject(*args, data=bytes(n*2))
            reject(*args[:-1], "00"*32, data=subset)
            reject(*args, data=subset[:-1]+bytes([subset[-1]^1]))
        print(seed, n, "parts matched")


if __name__ == "__main__":
    check()
