"""Compare complete custom proof responses with the celestia-rs application."""
import subprocess

from protocol import fields, frame, frames, msg, num, oracle
from signed_check import TARGET
from signed_replay import ROOT
from test_payment import sample


def query(path, data=b"", height=0):
    return msg(6, msg(1, data) + msg(2, b"/custom/" + path.encode()) + num(3, height))


def check():
    requests = []
    for req, _, _ in oracle((ROOT / "empty" / "abci.rec").read_bytes(), True):
        kind, _ = next(fields(req))
        if kind in (5, 20, 11):
            requests.append(req)
        if kind == 11:
            break
    offset = len(requests)
    for txs in ([], [b"foo"], [b"a"*472, b"b"*476, b"c"*2734],
                [b"x", sample(2800), sample(480, namespace=400)]):
        block = msg(2, b"".join(msg(1, t) for t in txs))
        for i in range(len(txs)+1):
            requests.append(query(f"txInclusionProof/{i}", block))
        for a,b in [(0,1), (0,4), (1,3), (2,8), (3,6), (4,5), (0,8), (7,16), (16,17)]:
            requests.append(query(f"shareInclusionProof/{a}/{b}", block))
    for path in ["txInclusionProof", "txInclusionProof/-5", "txInclusionProof/foo",
                 "shareInclusionProof/0", "shareInclusionProof/-1/2",
                 "shareInclusionProof/1/-2", "shareInclusionProof/1/1",
                 "txInclusionProof/9223372036854775808", "unknown"]:
        requests.append(query(path))
    requests.extend([query("txInclusionProof/0", block, 5), query("txInclusionProof/0", b"\xff")])
    stream = b"".join(map(frame, requests))
    actual = frames(subprocess.check_output([TARGET / "celestia-signed", "abci-signed"], input=stream))
    good = 0
    for i, (got, (_, expected, _)) in enumerate(zip(actual, oracle(stream), strict=True)):
        if i >= offset:
            good += 7 in dict(fields(next(fields(expected))[1]))
        assert got == expected, (i-offset, len(got), len(expected), got[:100], expected[:100])
    assert good >= 20
    print(len(requests)-offset, "queries matched including", good, "proofs")


if __name__ == "__main__":
    check()
